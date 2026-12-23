"""Verify and summarize 45 main runs per dataset size without starting MongoDB."""

import argparse
import csv
from collections import Counter
from pathlib import Path

from .batch import plan, preflight
from .check_runs import compare_plans, load_runs, measure, summarize
from .experiments import METHODS, OPS, SEED, SIZES
from .pilot import MIXES, save


def audit(folder, size="100k"):
    if size not in SIZES:
        raise ValueError(f"Unexpected size {size}")
    tasks = plan(False, size_filter=size)
    expected = {filename for _, _, filename in tasks}
    found = {path.name for path in folder.glob(f"{size}-*.json")}
    if found != expected:
        raise ValueError(f"Expected 45 main runs. Missing {sorted(expected - found)}, "
                         f"unexpected {sorted(found - expected)}")
    problems = preflight(tasks)
    if problems:
        raise ValueError("\n".join(problems))
    runs, environment = load_runs(folder, tasks, "main")
    mixes = {}
    for mix in MIXES:
        reference = runs[size, mix, 1, "no_index"]
        methods = {}
        for method in METHODS:
            repeats = [runs[size, mix, i, method] for i in (1, 2, 3)]
            compare_plans(reference, repeats)
            stats = summarize([measure(raw) for raw in repeats])
            stats["index_count"] = len(repeats[0]["indexes"])
            methods[method] = stats
        baseline = methods["no_index"]["latency_ms"]["mean"]
        for stats in methods.values():
            stats["speedup_vs_no_index"] = baseline / stats["latency_ms"]["mean"]
        mixes[mix] = {"plan_sha256": reference["plan_sha256"],
                      "operation_counts": dict(sorted(Counter(reference["operation_ids"]).items())),
                      "methods": methods}
    return {"scope": "main", "environment": environment, "size": size, "seed": SEED,
            "repeats": 3, "operations_per_pass": OPS, "runs": len(runs), "mixes": mixes}


def write_csv(path, report):
    columns = ("latency_ms", "p95_ms", "read_ms", "write_ms", "throughput_ops_s",
               "extra_index_mb", "build_s")
    with path.open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["size", "mix", "method", "repeats", "index_count", "speedup_vs_no_index"]
                        + [f"{key}_{stat}" for key in columns for stat in ("mean", "sample_sd")])
        for mix, group in report["mixes"].items():
            for method, stats in group["methods"].items():
                writer.writerow([report["size"], mix, method, report["repeats"], stats["index_count"],
                                 stats["speedup_vs_no_index"]]
                                + [stats[key][stat] for key in columns for stat in ("mean", "sample_sd")])


def summarize_sizes(folder, sizes):
    reports = [audit(folder / "main", size) for size in sizes]
    if any(r["environment"] != reports[0]["environment"] for r in reports):
        raise ValueError("Software versions differ across sizes")
    for report in reports:
        size = report["size"]
        save(folder / f"main-{size}.json", report)
        write_csv(folder / f"main-{size}.csv", report)
    count = sum(r["runs"] for r in reports)
    print(f"Validated {count} main runs and {count * OPS} timed operations.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path("results/benchmark"))
    parser.add_argument("--size", choices=(*SIZES, "all"), default="100k")
    args = parser.parse_args()
    summarize_sizes(args.folder, SIZES if args.size == "all" else [args.size])
