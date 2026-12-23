"""Complete missing recommendations, then resume the three-size main study."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from .advisor import run
from .batch import execute, plan, preflight
from .check_advisor import audit, summarize_advisors
from .check_main import summarize_sizes
from .experiments import SIZES, index_path
from .pilot import MIXES


def prepare(server):
    for size in SIZES:
        for mix in MIXES:
            folder = index_path(size, mix, "WACI").parent
            if not folder.exists():
                print("Generating WACI", size, mix, flush=True)
                folder.parent.mkdir(exist_ok=True, parents=True)
                # Publish the pair of files together only after a successful build.
                with TemporaryDirectory(dir=folder.parent) as work:
                    output = Path(work) / "complete"
                    run(server, size, mix, output)
                    output.rename(folder)
            row = audit(size, mix)
            print("Verified", size, mix, row["selected_queries"], row["actual_mb"], "MB", flush=True)
    summarize_advisors()


def main(server):
    prepare(server)
    jobs = plan(False)
    problems = preflight(jobs)
    if problems:
        raise ValueError("\n".join(problems))
    folder = Path("results/benchmark")
    for size in SIZES:
        subset = [item for item in jobs if item[0][0] == size]
        print("Checking and completing", size, len(subset), "main jobs", flush=True)
        execute(server, subset, folder / "main", "main")
        summarize_sizes(folder, SIZES[:SIZES.index(size) + 1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mongod", help="Local mongod executable for temporary instances")
    main(parser.parse_args().mongod)
