"""Step 4. Estimate candidate storage from measured sample index sizes."""

import argparse
import json
import os
from pathlib import Path

from pymongo import MongoClient

from .selectivity import SAMPLE_SEED, SIZES, make_sample
from .workload import KEY


def storage_stats(collection):
    pipeline = [{"$collStats": {"storageStats": {"scale": 1}}}]
    return next(collection.aggregate(pipeline))["storageStats"]


def measure_candidates(collection, candidates):
    """Build on a disposable collection with just the two permanent indexes."""
    indexes = collection.index_information()
    unique = indexes.get("uniq_hotel_guest_dateFrom", {})
    if (set(indexes) != {"_id_", "uniq_hotel_guest_dateFrom"}
            or unique.get("key") != [(field, 1) for field in KEY] or not unique.get("unique")):
        raise ValueError("Expected the two permanent indexes only")

    seen = {tuple(index["key"]) for index in indexes.values()}
    keys = []
    for candidate in candidates:
        key = tuple((field, direction) for field, direction in candidate["keys"])
        if not key or key in seen:
            raise ValueError("Empty, duplicate or permanent index in candidate list")
        seen.add(key)
        keys.append(key)

    names = [collection.create_index(list(key)) for key in keys]
    sizes = storage_stats(collection)["indexSizes"]
    if any(sizes.get(name, 0) <= 0 for name in names):
        raise RuntimeError("MongoDB did not report a positive size for every candidate")
    return [sizes[name] for name in names]


def estimate_storage(source, sample, proposal):
    if sample.database.name != "hotelbench_sample" or not sample.name.startswith("waci_"):
        raise ValueError("Build trial indexes only on a WACI scratch collection")
    if source.name != proposal["collection"] or proposal["dataset_seed"] != 2102:
        raise ValueError("Candidate report does not match the source dataset")
    total = source.count_documents({})
    count = sample.count_documents({})
    if total != SIZES[source.name] or count != total // 10:
        raise ValueError("Expected fresh source data and a 10% sample")

    # Keep logical document bytes separate from index storage for the budget.
    data_bytes = storage_stats(source)["size"]
    candidates = proposal["candidates"]
    sizes = measure_candidates(sample, candidates)
    rows = []
    for candidate, measured in zip(candidates, sizes):
        estimated = round(measured * total / count)
        rows.append({"queries": candidate["queries"], "keys": candidate["keys"],
                     "sample_bytes": measured, "estimated_bytes": estimated,
                     "estimated_mb": estimated / 1_000_000})

    return {
        "collection": source.name, "dataset_seed": proposal["dataset_seed"],
        "training_seed": proposal["training_seed"], "sample_seed": SAMPLE_SEED,
        "documents": total, "sample_documents": count, "scale_factor": total / count,
        "data_bytes": data_bytes, "candidates": rows, "no_esr": proposal.get("no_esr", False),
        "total_estimated_bytes": sum(row["estimated_bytes"] for row in rows),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proposal", type=Path)
    args = parser.parse_args()
    proposal = json.loads(args.proposal.read_text())
    with MongoClient(os.environ["ADVISOR_URI"]) as client:
        source = client.hotelbench[proposal["collection"]]
        with make_sample(source) as sample:
            print(json.dumps(estimate_storage(source, sample, proposal), indent=2))
