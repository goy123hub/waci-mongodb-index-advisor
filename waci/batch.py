"""Plan or run Step 8 using workload-specific index files."""

import argparse
import json
from pathlib import Path

from .experiments import SEED, SIZES, check_spec, index_path, matrix, run_job, validate


def plan(ablations, directory=None, size_filter=None):
    jobs = []
    for job in matrix(ablations):
        size, mix, repeat, method = job
        if size_filter is not None and size != size_filter:
            continue
        path = index_path(size, mix, method)
        if directory is not None:
            path = directory / f"{size}-{mix}-{method}.json"
        jobs.append((job, path, f"{size}-{mix}-{repeat}-{method}.json"))
    return jobs


def preflight(jobs):
    """Check every index file before starting any database."""
    problems = set()
    for (size, mix, repeat, method), path, filename in jobs:
        if not path.is_file():
            problems.add(f"Missing {path}")
            continue
        spec = json.loads(path.read_text())
        try:
            check_spec(spec, size, mix, method)
        except ValueError as error:
            problems.add(f"{path} {error}")
    return sorted(problems)


def execute(server, jobs, output, suite):
    fingerprints = {}
    for job, indexes, filename in jobs:
        path = output / filename
        if path.exists():
            row = json.loads(path.read_text())
            validate(row, job, SEED)
            if row["scope"] != suite or row["indexes"] != json.loads(indexes.read_text())["indexes"]:
                raise ValueError(f"Different study or index set in {path}")
        else:
            row = run_job(server, job, indexes, path, scope=suite)
        # Hold the generated workload constant across methods and repeats.
        group = job[:2]
        if fingerprints.setdefault(group, row["plan_sha256"]) != row["plan_sha256"]:
            raise ValueError(f"Workload mismatch in {path}. Do not pool these results.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=["main", "ablations"])
    parser.add_argument("--inputs", type=Path, help="Directory of group-approved index files")
    parser.add_argument("--size", choices=SIZES, help="Limit the suite to one dataset size")
    parser.add_argument("--output", type=Path, default=Path("results/benchmark"),
                        help="Parent folder for the suite's raw files")
    parser.add_argument("--run", metavar="MONGOD", help="Execute on the benchmark laptop")
    args = parser.parse_args()
    jobs = plan(args.suite == "ablations", args.inputs, args.size)
    if not jobs:
        parser.error("The ablation suite only covers 100k")
    problems = preflight(jobs)
    print(len(jobs), "planned runs,", len(set(path for _, path, _ in jobs)), "index files")
    for problem in problems:
        print(problem)
    if args.run:
        if problems:
            parser.error("Resolve the missing or invalid inputs before execution")
        if args.inputs is None and (args.suite, args.size) != ("main", "100k"):
            parser.error("Provide --inputs or select main --size 100k for repository inputs")
        execute(args.run, jobs, args.output / args.suite, args.suite)
