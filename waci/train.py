"""Profile one freshly loaded collection. Training writes persist until reload."""

import argparse
import json
import os
from collections import Counter
from random import Random

from pymongo import MongoClient

from .collect import collect
from .workload import READ_PERCENT, prepare, schedule


def train(db, app_uri, size, mix, training_seed, timed_seed):
    collection = db["bookings_" + size]
    if collection.count_documents({}) != int(size[:-1]) * 1000:
        raise ValueError("Reload the requested dataset before training")
    run_once = prepare(collection, mix)
    report = collect(db, app_uri, collection.name, run_once, training_seed, timed_seed, 4000)
    observed = {row["query"]: row["count"] for row in report["shapes"]}
    observed.update(report["writes"])
    if observed != Counter(schedule(mix, Random(training_seed))):
        raise RuntimeError("Recorded operation counts differ from the workload plan")
    report.update(mix=mix, operations=4000, dataset_seed=2102)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", choices=["100k", "500k", "1000k"], default="100k")
    parser.add_argument("--mix", choices=READ_PERCENT, default="read-heavy")
    parser.add_argument("--training-seed", type=int, default=2103)
    parser.add_argument("--timed-seed", type=int, required=True)
    args = parser.parse_args()
    with MongoClient(os.environ["ADVISOR_URI"]) as client:
        result = train(client.hotelbench, os.environ["APP_URI"], args.size, args.mix,
                       args.training_seed, args.timed_seed)
        print(json.dumps(result, indent=2))
