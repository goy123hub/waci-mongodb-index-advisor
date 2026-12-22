"""Step 5. Score candidate indexes and greedily pack a storage budget."""

import argparse
import json
from math import isclose, isfinite
from pathlib import Path

BUDGET_PERCENT = 20
DEFAULT_LAMBDA = 5
ABLATIONS = ("no-frequency", "no-esr", "no-budget", "no-write-penalty")


def affected_writes(keys, training):
    """One operation counts at most once, even when several keys change."""
    fields = {field for field, direction in keys}
    writes = training["writes"]
    affected = writes["W1"]
    if "status" in fields:
        affected += writes["W2"] + writes["W3"]
    elif fields.intersection({"dateTo", "totalPrice"}):
        affected += training["open_checkouts"]
    return affected


def validate(training, selectivity, storage):
    for field in ("collection", "dataset_seed", "training_seed"):
        if training[field] != selectivity[field] or training[field] != storage[field]:
            raise ValueError(f"Input reports disagree on {field}")
    if training["mix"] != selectivity["mix"] or training["training_seed"] == training["timed_seed"]:
        raise ValueError("Check workload mix and training/timed seeds")
    if (selectivity["sample_seed"] != storage["sample_seed"]
            or selectivity["sample_size"] != storage["sample_documents"]
            or not 0 < storage["sample_documents"] <= storage["documents"]):
        raise ValueError("Inconsistent sample metadata")

    shapes = {shape["query"]: shape for shape in training["shapes"]}
    reads = training["reads"]
    writes = training["writes"]
    if (reads <= 0 or sum(s["count"] for s in shapes.values()) != reads
            or reads + sum(writes.values()) != training["operations"]
            or not 0 <= training["open_checkouts"] <= writes["W3"]
            or min(writes.values()) < 0):
        raise ValueError("Inconsistent workload counts")

    queries = selectivity["queries"]
    assigned = [q for row in storage["candidates"] for q in row["queries"]]
    if sorted(assigned) != sorted(shapes) or queries.keys() != shapes.keys():
        raise ValueError("Each training query must be assigned exactly once")
    seen = {(("_id", 1),), (("hotelNo", 1), ("guestNo", 1), ("dateFrom", 1))}
    for row in storage["candidates"]:
        keys = tuple(map(tuple, row["keys"]))
        if (not keys or keys in seen or not row["queries"]
                or not isinstance(row["estimated_bytes"], int) or row["estimated_bytes"] <= 0):
            raise ValueError("Invalid or duplicate candidate")
        seen.add(keys)
        for q in row["queries"]:
            stats = queries[q]
            shape = shapes[q]
            if (tuple(map(tuple, stats["keys"])) != keys or stats["reads"] != shape["count"]
                    or not isclose(shape["frequency"], shape["count"] / reads)
                    or not 0 <= stats["selectivity"] <= 1
                    or not 0 <= stats["mean_sample_docs_examined_fixed_indexes"] <= storage["sample_documents"]
                    or stats["estimated_docs_full_scan"] != storage["documents"]
                    or not isclose(stats["estimated_docs_with_index"],
                                   storage["documents"] * stats["selectivity"])):
                raise ValueError(f"Inconsistent measurements for {q}")


def greedy(rows, budget):
    """Return ranked decisions. Skip an oversized key and try the next one."""
    remaining = budget
    decisions = []
    for row in sorted(rows, key=lambda r: (-r["score"], r["estimated_bytes"], r["queries"])):
        if row["score"] <= 0:
            reason = "nonpositive"
        elif remaining is not None and row["estimated_bytes"] > remaining:
            reason = "over_budget"
        else:
            reason = "selected"
            if remaining is not None:
                remaining -= row["estimated_bytes"]
        decisions.append(dict(row, decision=reason))
    return decisions


def recommend(training, selectivity, storage, penalty=DEFAULT_LAMBDA, baseline="full_scan",
              *, ablation=None):
    if ablation is not None and ablation not in ABLATIONS:
        raise ValueError("Unknown ablation")
    if ablation == "no-write-penalty":
        penalty = 0
    if not isfinite(penalty) or penalty < 0 or baseline not in ("full_scan", "fixed_indexes"):
        raise ValueError("Use a finite nonnegative lambda and a known baseline")
    validate(training, selectivity, storage)
    if ablation == "no-esr":
        # Reuse measurements only when the regenerated ordered keys match exactly.
        from .candidates import candidates
        expected = candidates(training["shapes"], {}, no_esr=True)
        measured = [{"keys": tuple(map(tuple, row["keys"])), "queries": row["queries"]}
                    for row in storage["candidates"]]
        if expected != measured:
            raise ValueError("Query order changed. Rerun Steps 2–4 with --no-esr at Step 2.")
    elif storage.get("no_esr") or selectivity.get("no_esr"):
        raise ValueError("Use ESR measurements for this variant")

    budget = None if ablation == "no-budget" else storage["data_bytes"] * BUDGET_PERCENT // 100
    total = sum(row["estimated_bytes"] for row in storage["candidates"])
    if total != storage["total_estimated_bytes"] or (budget is not None and not 0 < budget < total):
        raise ValueError("Check total estimated bytes and that the budget forces a choice")

    frequencies = {s["query"]: s["frequency"] for s in training["shapes"]}
    rows = []
    for candidate in storage["candidates"]:
        benefit = 0
        for q in candidate["queries"]:
            stats = selectivity["queries"][q]
            before = stats["estimated_docs_full_scan"]
            if baseline == "fixed_indexes":
                scale = storage["documents"] / storage["sample_documents"]
                before = stats["mean_sample_docs_examined_fixed_indexes"] * scale
            weight = 1 if ablation == "no-frequency" else frequencies[q]
            benefit += weight * (before - stats["estimated_docs_with_index"])

        writes = affected_writes(candidate["keys"], training)
        cost = penalty * writes
        size = candidate["estimated_bytes"]
        score = (benefit - cost) / (size / 1_000_000)
        rows.append({"queries": candidate["queries"], "keys": candidate["keys"],
                     "estimated_bytes": size, "benefit": benefit, "affected_writes": writes,
                     "write_penalty": cost, "score": score})

    ranked = greedy(rows, budget)
    chosen = [r for r in ranked if r["decision"] == "selected"]
    name = "WACI" if ablation is None else f"WACI-{ablation}"
    return {
        "collection": training["collection"], "mix": training["mix"],
        "dataset_seed": training["dataset_seed"], "training_seed": training["training_seed"],
        "sample_seed": storage["sample_seed"], "operations": training["operations"],
        "documents": storage["documents"], "reads": training["reads"], "writes": training["writes"],
        "baseline": baseline, "lambda": penalty, "budget_percent": BUDGET_PERCENT if budget is not None else None,
        "data_bytes": storage["data_bytes"], "budget_bytes": budget,
        "estimated_selected_bytes": sum(r["estimated_bytes"] for r in chosen),
        "ranked": ranked, "index_set": {"name": name, "indexes": [r["keys"] for r in chosen]},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("training", "selectivity", "storage"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--lambda", dest="penalty", type=float, default=DEFAULT_LAMBDA)
    parser.add_argument("--baseline", choices=["full_scan", "fixed_indexes"], default="full_scan")
    switches = parser.add_mutually_exclusive_group()
    for variant in ABLATIONS:
        switches.add_argument("--" + variant, dest="ablation", action="store_const", const=variant)
    args = parser.parse_args()
    inputs = [json.loads(path.read_text()) for path in (args.training, args.selectivity, args.storage)]
    print(json.dumps(recommend(*inputs, args.penalty, args.baseline, ablation=args.ablation), indent=2))
