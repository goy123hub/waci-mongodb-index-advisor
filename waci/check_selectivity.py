"""Validate Step 3 on a fresh isolated database and all saved 100k workloads."""

import json
import sys
from collections import Counter
from pathlib import Path

from bson import BSON

from .train import train
from .selectivity import SAMPLE_SEED, estimate, make_sample, sample_rows, training_filters
from .smoke import fresh_database
from .workload import KEY, READ_PERCENT


def check(server):
    proposal = json.loads(Path("results/candidates/100k-2103.json").read_text())
    results = {}
    with fresh_database(server, 27647) as (db, uri):
        source = db.bookings_100k
        original_indexes = source.index_information()
        with make_sample(source) as sample:
            # Compare booking keys since MongoDB generates new _id values on reload.
            expected = [tuple(row[k] for k in KEY) for row in sample_rows(source, SAMPLE_SEED)]
            actual = [tuple(row[k] for k in KEY) for row in sample.find({}).sort([(k, 1) for k in KEY])]
            assert expected == actual and len(set(actual)) == 10000
            assert sample.count_documents({"city": "London"}) > 0

            def verify(match, returned):
                # Force a separate collection scan regardless of the explain plan.
                count = sample.count_documents(match, hint={"$natural": 1})
                if count != returned:
                    raise AssertionError((match, count, returned))

            for mix in READ_PERCENT:
                report = json.loads(Path(f"results/training/100k-{mix}-2103.json").read_text())
                result = estimate(source, sample, report, proposal, verify)
                result["mongodb"] = db.client.server_info()["version"]
                results[mix] = result
        assert sample.name not in db.client.hotelbench_sample.list_collection_names()
        assert source.count_documents({}) == 100000
        assert source.index_information() == original_indexes
        # After the read-only checks, validate replay on a real write-heavy pass.
        report = json.loads(Path("results/training/100k-write-heavy-2103.json").read_text())
        expected = training_filters(source, report)
        db.create_collection("system.profile", capped=True, size=32 * 1024 * 1024)
        live = train(db, uri, "100k", "write-heavy", 2103, 2102)
        assert live["open_checkouts"] == report["open_checkouts"]
        recorded = {}
        for entry in db["system.profile"].find({"ns": source.full_name}):
            command = entry["command"]
            if "find" in command or "aggregate" in command:
                match = command["filter"] if "find" in command else command["pipeline"][0]["$match"]
                recorded.setdefault(command["comment"], Counter())[BSON.encode(match)] += 1
        assert recorded == expected
    return results


if __name__ == "__main__":
    print(json.dumps(check(sys.argv[1]), indent=2))
