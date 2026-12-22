"""Run the 36 approved ablations and nine matched full WACI controls locally."""

import argparse
import json
from pathlib import Path

from .batch import execute, preflight
from .experiments import ABLATION_METHODS, index_path
from .pilot import MIXES, inputs
from .score import recommend

OUTPUT = Path("results/local-ablations-100k")
SCOPE = "local 100k ablation study"
METHODS = ("WACI",) + ABLATION_METHODS


def jobs():
    """Rotate the method order across blocks, keeping all runs sequential."""
    tasks = []
    for block, mix in enumerate(reversed(MIXES)):
        training, selectivity, storage = inputs(mix)
        for method in METHODS:
            path = index_path("100k", mix, method)
            variant = None if method == "WACI" else method.removeprefix("WACI-")
            expected = recommend(training, selectivity, storage, ablation=variant)["index_set"]
            spec = json.loads(path.read_text())
            if any(spec[key] != value for key, value in expected.items()):
                raise ValueError(f"Saved indexes differ from the advisor for {path}")
        for repeat in (1, 2, 3):
            offset = (3 * block + repeat - 1) % len(METHODS)
            for method in METHODS[offset:] + METHODS[:offset]:
                job = ("100k", mix, repeat, method)
                filename = f"100k-{mix}-{repeat}-{method}.json"
                tasks.append((job, index_path("100k", mix, method), filename))
    return tasks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mongod", help="Path to mongod")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    tasks = jobs()
    problems = preflight(tasks)
    if problems:
        parser.error("\n".join(problems))
    execute(args.mongod, tasks, args.output / "raw", SCOPE)
