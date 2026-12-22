"""Verify and summarize the 45 final 100k main runs without starting MongoDB."""

import argparse
import csv
from collections import Counter
from pathlib import Path

from .batch import plan, preflight
from .check_runs import compare_plans, load_runs, measure, summarize
from .experiments import METHODS, OPS, SEED
from .pilot import MIXES, save


def audit(folder):
    tasks = plan(False, size_filter="100k")
    expected = {filename for _, _, filename in tasks}
    found = {path.name for path in folder.glob("100k-*.json")}
    if found != expected:
        raise ValueError(f"Expected 45 main runs. Missing {sorted(expected - found)}, "
                         f"unexpected {sorted(found - expected)}")
    problems = preflight(tasks)
    if problems:
        raise ValueError("\n".join(problems))
    runs, environment = load_runs(folder, tasks, "main")
    mixes = {}
    for mix in MIXES:
        reference = runs["100k", mix, 1, "no_index"]
        methods = {}
        for method in METHODS:
            repeats = [runs["100k", mix, i, method] for i in (1, 2, 3)]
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
    return {"scope": "main", "environment": environment, "size": "100k", "seed": SEED,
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path("results/benchmark"))
    folder = parser.parse_args().folder
    report = audit(folder / "main")
    save(folder / "main-100k.json", report)
    write_csv(folder / "main-100k.csv", report)
    print(f'Validated {report["runs"]} main runs and {report["runs"] * OPS} timed operations.')
