"""Validate one timed suite and summarize repeat measurements."""

import json
from math import ceil, isclose, isfinite
from statistics import mean, stdev

from .experiments import OPS, SEED, validate


def check_pass(raw, job, spec, scope):
    validate(raw, job, SEED)
    if (raw["scope"] != scope or raw["dataset_seed"] != 2102 or not raw["fresh_reload"]
            or raw["warmup_passes"] != 1 or raw["indexes"] != spec["indexes"]
            or raw["index_set_name"] != spec["name"]
            or raw["advisor_seconds"] != spec.get("advisor_seconds", spec.get("advisor_time_s"))):
        raise ValueError(f"Incorrect data, index set or run conditions for {job}")
    names = {"harness_" + "_".join(f"{field}_{order}" for field, order in key)
             for key in raw["indexes"]}
    if names != set(raw["index_bytes"]) or names != set(raw["build_seconds"]):
        raise ValueError(f"Index measurements differ from built keys for {job}")
    if any(not isfinite(t) or t < 0 for t in raw["build_seconds"].values()):
        raise ValueError(f"Invalid build duration for {job}")

    times = raw["latency_ms"]
    if any(not isfinite(t) or t < 0 for t in times):
        raise ValueError(f"Invalid operation latency for {job}")
    # Recompute counts, averages and nearest-rank percentiles from the individual timings.
    groups = {"all searches": [], "all writes": []}
    for op, latency in zip(raw["operation_ids"], times):
        groups.setdefault(op, []).append(latency)
        groups["all searches" if op.startswith("Q") else "all writes"].append(latency)
    metrics = raw["metrics"]
    for key, values in groups.items():
        label, = [k[:-6] for k in metrics if k.startswith(key + " ") and k.endswith(" count")]
        ordered = sorted(values)
        stats = {"count": len(values), "avg (ms)": mean(values),
                 "p95 (ms)": ordered[ceil(.95 * len(values)) - 1],
                 "p99 (ms)": ordered[ceil(.99 * len(values)) - 1]}
        for stat, number in stats.items():
            if not isclose(number, metrics[f"{label} {stat}"]):
                raise ValueError(f"Incorrect {label} {stat} for {job}")


def measure(raw):
    result = {
        "latency_ms": raw["mean_latency_ms"],
        "p95_ms": sorted(raw["latency_ms"])[ceil(OPS * .95) - 1],
        "read_ms": raw["metrics"]["all searches avg (ms)"],
        "write_ms": raw["metrics"]["all writes avg (ms)"],
        "throughput_ops_s": raw["metrics"]["throughput (ops/s)"],
        "extra_index_mb": sum(raw["index_bytes"].values()) / 1_000_000,
        "build_s": sum(raw["build_seconds"].values()),
    }
    for label, value in raw["metrics"].items():
        if label.startswith(("Q", "W")) and label.endswith(" avg (ms)"):
            result[label.split()[0] + "_ms"] = value
    return result


def summarize(rows):
    stats = {}
    for key in rows[0]:
        values = [row[key] for row in rows]
        stats[key] = {"mean": mean(values), "sample_sd": stdev(values)}
    return stats


def load_runs(raw_dir, tasks, scope):
    runs = {}
    environment = None
    for job, path, filename in tasks:
        raw = json.loads((raw_dir / filename).read_text())
        check_pass(raw, job, json.loads(path.read_text()), scope)
        versions = {k: raw[k] for k in ("mongodb", "python", "pymongo", "harness_base")}
        if environment is None:
            environment = versions
        if environment != versions:
            raise ValueError(f"Software environment changed at {filename}")
        runs[job] = raw

    return runs, environment


def compare_plans(control, repeats):
    for raw in repeats:
        if (raw["plan_sha256"] != control["plan_sha256"]
                or raw["operation_ids"] != control["operation_ids"]):
            raise ValueError(f"Workload mismatch in {raw['mix']} {raw['method']}")
