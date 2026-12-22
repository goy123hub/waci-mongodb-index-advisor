"""Audit raw local timed runs, then compute means and sample SDs across repeats."""

import argparse
from collections import Counter
from pathlib import Path

from .check_runs import compare_plans, load_runs, measure, summarize
from .experiments import OPS, SEED
from .pilot import MIXES, save
from .timed_ablations import METHODS, OUTPUT, SCOPE, jobs


def audit(folder):
    tasks = jobs()
    raw_dir = folder / "raw"
    expected = {filename for job, spec, filename in tasks}
    if {p.name for p in raw_dir.glob("*.json")} != expected:
        raise ValueError("Expected exactly 36 ablation files and 9 full WACI controls")
    runs, environment = load_runs(raw_dir, tasks, SCOPE)
    mixes = {}
    for mix in MIXES:
        control = runs["100k", mix, 1, "WACI"]
        counts = Counter(control["operation_ids"])
        summaries = {}
        for method in METHODS:
            repeats = [runs["100k", mix, i, method] for i in (1, 2, 3)]
            compare_plans(control, repeats)
            measurements = [measure(r) for r in repeats]
            stats = summarize(measurements)
            baseline = summaries.get("WACI", stats)["latency_ms"]["mean"]
            stats["latency_change_pct_vs_full"] = 100 * (stats["latency_ms"]["mean"] / baseline - 1)
            stats["same_indexes_as_full"] = sorted(repeats[0]["indexes"]) == sorted(control["indexes"])
            stats["index_count"] = len(repeats[0]["indexes"])
            summaries[method] = stats
        mixes[mix] = {"plan_sha256": control["plan_sha256"], "operation_counts": dict(sorted(counts.items())),
                      "methods": summaries}
    return {"scope": SCOPE, "environment": environment, "size": "100k", "seed": SEED,
            "repeats": 3, "operations_per_pass": OPS, "ablation_runs": 36, "control_runs": 9,
            "mixes": mixes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    folder = parser.parse_args().output
    summary = audit(folder)
    save(folder / "summary.json", summary)
    for mix, group in summary["mixes"].items():
        for method, stats in group["methods"].items():
            timing = stats["latency_ms"]
            print(mix, method, f'{timing["mean"]:.3f} ± {timing["sample_sd"]:.3f} ms',
                  f'{stats["extra_index_mb"]["mean"]:.3f} MB', stats["same_indexes_as_full"])
