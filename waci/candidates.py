"""Step 2. Build possible index keys from a Step 1 profiler report."""

import argparse
import json
import os
from pathlib import Path

from pymongo import MongoClient

from .workload import WEIGHTS, gen


def measure_q4(collection):
    """Count each range independently after the city equality, in one scan."""
    group = {
        "_id": "$city",
        "total": {"$sum": 1},
        "stars": {"$sum": {"$cond": [{"$gte": ["$stars", 4]}, 1, 0]}},
        "price": {"$sum": {"$cond": [{"$lt": ["$price", 150]}, 1, 0]}},
    }
    cities = {}
    for row in collection.aggregate([{"$group": group}]):
        name = row.pop("_id")
        cities[name] = row

    # Q4 draws cities by Zipf. Average the within-city fractions using those odds.
    shares = {"stars": 0.0, "price": 0.0}
    for name, weight in zip(gen.CITIES, WEIGHTS):
        row = cities[name]
        for field in shares:
            shares[field] += weight * row[field] / row["total"]
    return {"matching_share": shares, "counts_by_city": dict(sorted(cities.items()))}


def esr_key(shape, shares):
    """Return ordered (field, direction) pairs. A field occurs only once."""
    equality = []
    ranges = []
    for field, operators in shape["filter"].items():
        if list(operators) == ["$eq"] or (shape["query"] == "Q6" and list(operators) == ["$in"]):
            equality.append(field)
        elif operators and set(operators) <= {"$gt", "$gte", "$lt", "$lte"}:
            ranges.append(field)
        else:
            raise ValueError(f"Unsupported operators for {field}: {operators}")

    if len(ranges) > 1:
        ranges.sort(key=lambda field: shares[field])
    sort = dict(shape["sort"])
    # Insertion order keeps a sort-and-range field in its sort position.
    fields = dict.fromkeys(equality + list(sort) + ranges)
    return tuple((field, sort.get(field, 1)) for field in fields)


def query_order_key(shape):
    """Keep filter order, then append sort-only fields in their original order."""
    sort = dict(shape["sort"])
    fields = dict.fromkeys(list(shape["filter"]) + list(sort))
    return tuple((field, sort.get(field, 1)) for field in fields)


def candidates(shapes, shares, *, no_esr=False):
    """Merge duplicate and prefix keys, attributing each shape once."""
    grouped = {}
    for shape in shapes:
        key = query_order_key(shape) if no_esr else esr_key(shape, shares)
        grouped.setdefault(key, []).append(shape["query"])

    # Longer keys come first. Break ties alphabetically for repeatable output.
    kept = {}
    for key in sorted(grouped, key=lambda k: (-len(k), k)):
        for longer in kept:
            if longer[:len(key)] == key:
                kept[longer].extend(grouped[key])
                break
        else:
            kept[key] = grouped[key]

    rows = [{"keys": key, "queries": sorted(ids)} for key, ids in kept.items()]
    return sorted(rows, key=lambda row: row["queries"])


def propose(collection, report, *, no_esr=False):
    if collection.name != report["collection"]:
        raise ValueError("Use the same collection size as the training report")
    q4 = {"matching_share": {}} if no_esr else measure_q4(collection)
    rows = candidates(report["shapes"], q4["matching_share"], no_esr=no_esr)
    return {"collection": collection.name, "mix": report["mix"],
            "training_seed": report["training_seed"], "dataset_seed": report["dataset_seed"],
            "candidates": rows, "q4": q4, "no_esr": no_esr}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--no-esr", action="store_true")
    args = parser.parse_args()
    report = json.loads(args.report.read_text())
    with MongoClient(os.environ["ADVISOR_URI"]) as client:
        bookings = client.hotelbench[report["collection"]]
        print(json.dumps(propose(bookings, report, no_esr=args.no_esr), indent=2))
