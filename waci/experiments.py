"""Step 8. Run Member B's harness on disposable data. Default to a local pilot."""

import argparse
import json
import math
import os
import platform
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import pymongo

from .pilot import MIXES
from .score import ABLATIONS
from .smoke import fresh_database

METHODS = ("WACI", "no_index", "naive", "mindexer", "autoindex")
ABLATION_METHODS = tuple("WACI-" + variant for variant in ABLATIONS)
SIZES = ("100k", "500k", "1000k")
PILOT = Path("results/pilot-q1q8")
OPS = 4000
SEED = 2102


def matrix(ablations=False):
    methods = ABLATION_METHODS if ablations else METHODS
    sizes = ("100k",) if ablations else SIZES
    return [(size, mix, repeat, method) for size in sizes for mix in MIXES
            for repeat in (1, 2, 3) for method in methods]


def index_path(size, mix, method):
    if method == "WACI":
        return Path(f"results/advisor/{size}-{mix}/{size}-{mix}-WACI.json")
    if method == "mindexer":
        return Path(f"indexsets/mindexer_{size}.json")
    if method in ABLATION_METHODS:
        return Path(f"results/ablations/{size}-{mix}-{method[5:]}-indexes.json")
    return Path(f"indexsets/{method}.json")


def check_spec(spec, size, mix, method, seed=SEED):
    names = {method}
    if method == "mindexer":
        names.add(f"mindexer_{size}")
    if (spec.get("name") not in names or spec.get("size", size) != size
            or spec.get("mix", mix) != mix or not isinstance(spec.get("indexes"), list)):
        raise ValueError("Check index file name, size, mix and format")
    if method.startswith("WACI") and spec.get("training_seed", 2103) == seed:
        raise ValueError("Training and timed seeds must differ")
    if method == "no_index" and spec["indexes"]:
        raise ValueError("Expected no extra indexes")


def validate(raw, job, seed):
    size, mix, repeat, method = job
    if (raw["size"], raw["mix"], raw["repeat"], raw["method"]) != job or raw["seed"] != seed:
        raise ValueError("Incorrect run identifiers")
    counts = Counter(raw["operation_ids"])
    expected = {f"Q{i}" for i in range(1, 9)} | {"W1", "W2", "W3"}
    if set(counts) != expected or sum(counts.values()) != OPS or raw["operations"] != OPS:
        raise ValueError("Incomplete operation plan")
    if raw["profiler"] != "off" or len(raw["latency_ms"]) != OPS or min(raw["latency_ms"]) < 0:
        raise ValueError("Invalid timed pass")
    if (not math.isclose(sum(raw["latency_ms"]) / OPS, raw["mean_latency_ms"])
            or not math.isclose(OPS / raw["elapsed_seconds"], raw["metrics"]["throughput (ops/s)"])):
        raise ValueError("Latency or throughput does not match the raw measurements")
    if len(raw["index_bytes"]) != len(raw["indexes"]) or any(n <= 0 for n in raw["index_bytes"].values()):
        raise ValueError("Missing index sizes")


def run_job(server, job, indexes, destination, seed=SEED, scope="local pilot"):
    size, mix, repeat, method = job
    if destination.exists():
        raise FileExistsError(destination)
    spec = json.loads(indexes.read_text())
    check_spec(spec, size, mix, method, seed)
    documents = int(size[:-1]) * 1000
    with fresh_database(server, 27649, documents) as (db, uri), TemporaryDirectory() as tmp:
        command = [sys.executable, "harness/run.py", "--size", size, "--workload", mix,
                   "--indexes", str(indexes), "--ops", str(OPS), "--runs", "1",
                   "--seed", str(seed), "--repeat", str(repeat)]
        advisor_time = spec.get("advisor_seconds", spec.get("advisor_time_s"))
        if advisor_time is not None:
            command.extend(["--advisor-time", str(advisor_time)])
        for phase in ("warmup", "timed"):
            if phase == "timed":
                # Only the private server created above is ever reloaded.
                subprocess.run([sys.executable, "code/generate_bookings.py", "--uri", uri,
                                "--n", str(documents), "--drop", "--summary", str(Path(tmp) / "data.json")],
                               check=True, stdout=subprocess.DEVNULL)
            print(method, size, mix, repeat, phase, flush=True)
            output = Path(tmp) / f"{phase}.json"
            subprocess.run(command + ["--raw-file", str(output)], check=True,
                           env=dict(os.environ, HOTELBENCH_URI=uri), stdout=subprocess.DEVNULL)
            if not output.exists():
                raise RuntimeError("Harness ended without a complete raw run")
            raw = json.loads(output.read_text())
            if raw["method"] != spec["name"] or raw["advisor_seconds"] != advisor_time:
                raise ValueError("Harness metadata differs from the index file")
            raw["index_set_name"] = raw["method"]
            raw["method"] = method
            validate(raw, job, seed)
            if raw["indexes"] != spec["indexes"]:
                raise ValueError("Index set changed during the run")
            if phase == "warmup":
                warmup_plan = raw["plan_sha256"]
        if raw["plan_sha256"] != warmup_plan:
            raise ValueError("Warm-up and measured workload differed")
        raw.update(dataset_seed=2102, warmup_passes=1, fresh_reload=True,
                   mongodb=db.client.server_info()["version"], python=platform.python_version(),
                   pymongo=pymongo.version, harness_base="53419ec", scope=scope,
                   index_file=str(indexes))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x") as file:
        json.dump(raw, file, allow_nan=False)
    print("Saved", destination, raw["mean_latency_ms"], "ms", flush=True)
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", help="Path to mongod")
    parser.add_argument("--methods", nargs="+", choices=METHODS, default=["WACI"])
    parser.add_argument("--output", type=Path, default=PILOT, help="Fresh pilot output folder")
    args = parser.parse_args()
    for method in args.methods:
        job = ("100k", "read-heavy", 1, method)
        path = args.output / f"100k-read-heavy-1-{method}.json"
        result = run_job(args.server, job, index_path("100k", "read-heavy", method), path)
        for other in args.output.glob("100k-read-heavy-1-*.json"):
            if json.loads(other.read_text())["plan_sha256"] != result["plan_sha256"]:
                raise ValueError(f"Different workload in {other}. Do not compare runs.")


if __name__ == "__main__":
    main()
