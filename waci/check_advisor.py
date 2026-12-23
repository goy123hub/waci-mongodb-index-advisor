"""Recompute the saved WACI recommendations and verify the full-size builds."""

import csv
import json
from collections import Counter
from math import isclose
from pathlib import Path
from random import Random

from .experiments import OPS, SEED, SIZES, check_spec, index_path
from .pilot import MIXES
from .score import recommend
from .workload import schedule


def audit(size, mix):
    path = index_path(size, mix, "WACI")
    spec = json.loads(path.read_text())
    check_spec(spec, size, mix, "WACI")
    report = json.loads(path.with_name("report.json").read_text())
    training, sample, build = report["training"], report["storage"], report["build"]
    documents = int(size[:-1]) * 1000
    counts = {shape["query"]: shape["count"] for shape in training["shapes"]}
    counts.update(training["writes"])
    if (training["collection"] != "bookings_" + size or training["mix"] != mix
            or training["operations"] != OPS or training["training_seed"] != 2103
            or training["timed_seed"] != SEED or training["dataset_seed"] != 2102
            or counts != Counter(schedule(mix, Random(2103)))):
        raise ValueError(f"Wrong training workload in {path}")
    if (sample["documents"] != documents or sample["sample_documents"] != documents // 10
            or sample["sample_seed"] != 2104 or sample["scale_factor"] != 10
            or any(row["estimated_bytes"] != 10 * row["sample_bytes"] for row in sample["candidates"])):
        raise ValueError(f"Wrong sample or size estimates in {path}")
    selected = recommend(training, report["selectivity"], sample)
    expected = dict(selected["index_set"], size=size, mix=mix, training_seed=2103,
                    advisor_seconds=report["advisor_seconds"])
    if (selected != report["selection"] or spec != expected
            or not isclose(report["profile_seconds"] + report["steps_2_to_5_seconds"],
                           spec["advisor_seconds"])):
        raise ValueError(f"Recommendation or timing mismatch in {path}")
    sizes, times = build["bytes_by_index"], build["seconds_by_index"]
    limit = selected["budget_bytes"]
    if (build["account"] != "advisorAdmin" or sizes.keys() != times.keys()
            or len(sizes) != len(spec["indexes"]) or not sizes
            or min(sizes.values()) <= 0 or min(times.values()) <= 0
            or not isclose(sum(times.values()), build["build_seconds"])
            or sum(sizes.values()) != build["actual_bytes"] or build["budget_bytes"] != limit
            or max(build["actual_bytes"], selected["estimated_selected_bytes"]) > limit):
        raise ValueError(f"Build or budget mismatch in {path}")
    selected_queries = [q for row in selected["ranked"] if row["decision"] == "selected"
                        for q in row["queries"]]
    return dict(size=size, mix=mix, documents=documents, sample_documents=documents // 10,
                selected_queries=" ".join(selected_queries), index_count=len(sizes),
                estimated_mb=selected["estimated_selected_bytes"] / 1e6,
                actual_mb=build["actual_bytes"] / 1e6, budget_mb=limit / 1e6,
                advisor_s=spec["advisor_seconds"], build_s=build["build_seconds"],
                mongodb=report["mongodb"], index_file=str(path))


def summarize_advisors():
    rows = [audit(size, mix) for size in SIZES for mix in MIXES]
    with Path("results/advisor/recommendations.csv").open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Verified {len(rows)} WACI recommendations and full-size builds.")


if __name__ == "__main__":
    summarize_advisors()
