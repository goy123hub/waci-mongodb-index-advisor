"""Reproduce the local 100k score comparisons. No database writes or timed runs."""

import json
from pathlib import Path

from .score import DEFAULT_LAMBDA, recommend

RESULTS = Path("results")
MIXES = ("read-heavy", "mixed", "write-heavy")
LAMBDAS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 10)


def inputs(mix):
    training = RESULTS / f"training/100k-{mix}-2103.json"
    selectivity = RESULTS / f"selectivity/100k-{mix}-2103.json"
    storage = RESULTS / "storage/100k-estimates-2103.json"
    return [json.loads(path.read_text()) for path in (training, selectivity, storage)]


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def main():
    folder = RESULTS / "scoring"
    folder.mkdir(parents=True, exist_ok=True)
    summary = []
    for mix in MIXES:
        reports = inputs(mix)
        for baseline in ("full_scan", "fixed_indexes"):
            for penalty in LAMBDAS:
                result = recommend(*reports, penalty, baseline)
                chosen = [r["queries"] for r in result["ranked"] if r["decision"] == "selected"]
                summary.append({"mix": mix, "baseline": baseline, "lambda": penalty,
                                "budget_bytes": result["budget_bytes"], "selected": chosen,
                                "estimated_selected_bytes": result["estimated_selected_bytes"]})
                if penalty == DEFAULT_LAMBDA:
                    if baseline == "full_scan":
                        save(folder / f"100k-{mix}-2103.json", result)
                        save(folder / f"100k-{mix}-indexes.json", result["index_set"])
                    else:
                        save(folder / f"100k-{mix}-fixed-2103.json", result)
                    print(mix, baseline, chosen, result["estimated_selected_bytes"], "bytes")
    save(folder / "100k-sweep-2103.json", {
        "collection": "bookings_100k", "training_seed": 2103, "sample_seed": 2104,
        "dataset_seed": 2102, "chosen_lambda": DEFAULT_LAMBDA, "comparisons": summary,
    })


if __name__ == "__main__":
    main()
