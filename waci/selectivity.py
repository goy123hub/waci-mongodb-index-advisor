"""Step 3. Estimate the fraction of bookings matching each training filter."""

import argparse
import json
import os
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from random import Random
from uuid import uuid4

from bson import BSON
from pymongo import MongoClient

from .candidates import candidates
from .workload import KEY, prepare_operations

SAMPLE_SEED = 2104
SIZES = {"bookings_100k": 100000, "bookings_500k": 500000, "bookings_1000k": 1000000}


def sample_rows(source, seed):
    """Choose 10% without replacement, in stable booking-key order across reloads."""
    size = SIZES[source.name]
    if source.count_documents({}) != size:
        raise ValueError("Reload the fresh dataset before sampling")
    positions = set(Random(seed).sample(range(size), size // 10))
    ordered = source.find({}).sort([(field, 1) for field in KEY])
    return [row for position, row in enumerate(ordered) if position in positions]


@contextmanager
def make_sample(source):
    rows = sample_rows(source, SAMPLE_SEED)
    scratch = source.database.client["hotelbench_sample"]
    sample = scratch.create_collection("waci_" + uuid4().hex)
    try:
        sample.insert_many(rows)
        sample.create_index([(field, 1) for field in KEY], unique=True,
                            name="uniq_hotel_guest_dateFrom")
        yield sample
    finally:
        sample.drop()


def training_filters(source, report):
    """Replay all random draws, including writes, without executing any of them."""
    if source.name != report["collection"] or report["dataset_seed"] != 2102:
        raise ValueError("Training report does not match the source dataset")
    if report["training_seed"] == report["timed_seed"]:
        raise ValueError("Training and timed seeds must differ")
    operations = prepare_operations(source, report["mix"])
    filters = {}
    counts = Counter()
    for op, parameters in operations(Random(report["training_seed"])):
        counts[op] += 1
        if op.startswith("Q"):
            match, _, _ = parameters
            # BSON preserves dates and makes repeated filter documents hashable.
            filters.setdefault(op, Counter())[BSON.encode(match)] += 1
    expected = {shape["query"]: shape["count"] for shape in report["shapes"]}
    expected.update(report["writes"])
    if counts != expected:
        raise ValueError("Replayed operation counts differ from the profiler report")
    return filters


def summarize_filters(sample, filters, size, sample_size, verify=None):
    matches = 0
    examined = 0
    zero_reads = 0
    for encoded, repeats in filters.items():
        match = BSON(encoded).decode()
        # Measure matching bookings before Q6 groups or Q7 limits the results.
        stats = sample.find(match).explain()["executionStats"]
        if not stats["executionSuccess"]:
            raise RuntimeError("MongoDB could not execute a sample filter")
        returned = stats["nReturned"]
        if verify:
            verify(match, returned)
        matches += returned * repeats
        examined += stats["totalDocsExamined"] * repeats
        if returned == 0:
            zero_reads += repeats

    reads = sum(filters.values())
    share = matches / (reads * sample_size)
    return {
        "reads": reads, "distinct_filters": len(filters), "zero_match_reads": zero_reads,
        "sample_matches_including_repeats": matches, "selectivity": share,
        "mean_sample_docs_examined_fixed_indexes": examined / reads,
        "estimated_docs_full_scan": size, "estimated_docs_with_index": size * share,
    }


def estimate(source, sample, report, proposal, verify=None):
    size = SIZES[source.name]
    sample_size = sample.count_documents({})
    if sample_size != size // 10:
        raise ValueError("Expected a 10% sample")
    for field in ("collection", "dataset_seed", "training_seed"):
        if proposal[field] != report[field]:
            raise ValueError(f"Candidate and training reports disagree on {field}")
    # A proposal may be shared across mixes only when the actual keys agree.
    expected = candidates(report["shapes"], proposal["q4"]["matching_share"],
                          no_esr=proposal.get("no_esr", False))
    if json.loads(json.dumps(expected)) != json.loads(json.dumps(proposal["candidates"])):
        raise ValueError("Candidate keys differ from the training shapes")
    filters = training_filters(source, report)
    keys = {}
    for candidate in proposal["candidates"]:
        for query in candidate["queries"]:
            if query in keys:
                raise ValueError(f"Duplicate assignment for {query}")
            keys[query] = candidate["keys"]
    if keys.keys() != filters.keys():
        raise ValueError("Candidate coverage differs from the training queries")

    results = {}
    for query in sorted(filters):
        row = summarize_filters(sample, filters[query], size, sample_size, verify)
        row["keys"] = keys[query]
        results[query] = row
    return {"collection": source.name, "mix": report["mix"], "dataset_seed": report["dataset_seed"],
            "training_seed": report["training_seed"], "sample_seed": SAMPLE_SEED,
            "sample_size": sample_size, "queries": results, "no_esr": proposal.get("no_esr", False)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("training", type=Path)
    parser.add_argument("candidates", type=Path)
    args = parser.parse_args()
    report = json.loads(args.training.read_text())
    proposal = json.loads(args.candidates.read_text())
    with MongoClient(os.environ["ADVISOR_URI"]) as client:
        source = client.hotelbench[report["collection"]]
        with make_sample(source) as sample:
            print(json.dumps(estimate(source, sample, report, proposal), indent=2))
