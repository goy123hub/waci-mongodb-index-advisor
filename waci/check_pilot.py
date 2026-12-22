"""Audit the local Step 8 pilot without running MongoDB or changing raw files."""

import argparse
import json
from pathlib import Path
from collections import Counter
from math import isclose
from statistics import mean

from .experiments import METHODS, PILOT, SEED, index_path, validate


def audit(folder=PILOT):
    results = []
    reference = None
    for method in METHODS:
        job = ("100k", "read-heavy", 1, method)
        path = folder / f"100k-read-heavy-1-{method}.json"
        raw = json.loads(path.read_text())
        validate(raw, job, SEED)
        if raw["scope"] != "local pilot" or raw["dataset_seed"] != 2102 or not raw["fresh_reload"]:
            raise ValueError(f"Invalid run provenance in {path}")
        if raw["harness_base"] != "c932923":
            spec = json.loads(index_path("100k", "read-heavy", method).read_text())
            if spec["indexes"] != raw["indexes"] or raw["advisor_seconds"] != spec.get(
                    "advisor_seconds", spec.get("advisor_time_s")):
                raise ValueError(f"Index file no longer matches {path}")
        signature = (raw["plan_sha256"], raw["operation_ids"], raw["mongodb"],
                     raw["python"], raw["pymongo"], raw["harness_base"])
        if reference is None:
            reference = signature
        if signature != reference:
            raise ValueError(f"Inconsistent workload or environment in {path}")

        counts = Counter(raw["operation_ids"])
        for key, value in raw["metrics"].items():
            if key.endswith(" count") and key[0] in "QW":
                if counts[key.split()[0]] != value:
                    raise ValueError(f"Operation count mismatch in {path}")
        for prefix, group in [("Q", "all searches"), ("W", "all writes")]:
            times = [t for op, t in zip(raw["operation_ids"], raw["latency_ms"]) if op.startswith(prefix)]
            if (len(times) != raw["metrics"][group + " count"]
                    or not isclose(mean(times), raw["metrics"][group + " avg (ms)"])):
                raise ValueError(f"Incorrect {group} timings in {path}")
        results.append({"method": method, "mix": raw["mix"], "size": raw["size"],
                        "repeat": raw["repeat"], "seed": raw["seed"],
                        "mean_latency_ms": raw["mean_latency_ms"],
                        "throughput_ops_s": raw["metrics"]["throughput (ops/s)"],
                        "extra_index_bytes": sum(raw["index_bytes"].values()),
                        "build_seconds": sum(raw["build_seconds"].values()),
                        "advisor_seconds_from_file": raw["advisor_seconds"], "raw_file": path.name})
    return {"scope": "Local integration pilot only", "harness_base": reference[-1],
            "plan_sha256": reference[0], "counts": dict(sorted(counts.items())), "runs": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PILOT)
    print(json.dumps(audit(parser.parse_args().output), indent=2))
