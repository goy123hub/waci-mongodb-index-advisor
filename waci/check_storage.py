"""Check Step 4 estimates against real builds on an isolated 100k server."""

import json
import sys
from pathlib import Path

from .selectivity import make_sample
from .smoke import fresh_database
from .storage import estimate_storage, measure_candidates, storage_stats
from .workload import READ_PERCENT


def check(server):
    proposal = json.loads(Path("results/candidates/100k-2103.json").read_text())
    with fresh_database(server, 27648) as (db, _):
        source = db.bookings_100k
        before = source.index_information()
        with make_sample(source) as sample:
            estimates = estimate_storage(source, sample, proposal)
            assert len(sample.index_information()) == 10
            assert source.index_information() == before
            assert source.count_documents({}) == 100000
        assert sample.name not in db.client.hotelbench_sample.list_collection_names()

        # All three mixes must refer to the same keys before sharing estimates.
        for mix in READ_PERCENT:
            path = Path(f"results/selectivity/100k-{mix}-2103.json")
            report = json.loads(path.read_text())
            assert report["sample_seed"] == estimates["sample_seed"]
            assert report["sample_size"] == estimates["sample_documents"]
            for row in estimates["candidates"]:
                for query in row["queries"]:
                    assert row["keys"] == report["queries"][query]["keys"]

        # This full build is validation only. It never supplies advisor scores.
        actual = measure_candidates(source, proposal["candidates"])
        stats = storage_stats(source)
        fixed = sum(stats["indexSizes"][name] for name in before)
        assert sum(actual) == stats["totalIndexSize"] - fixed
        comparison = []
        for row, measured in zip(estimates["candidates"], actual):
            error = row["estimated_bytes"] - measured
            comparison.append({"queries": row["queries"], "actual_bytes": measured,
                               "error_bytes": error, "error_percent": 100 * error / measured})
        return {"mongodb": db.client.server_info()["version"], "estimates": estimates,
                "validation": {"candidates": comparison, "total_actual_bytes": sum(actual),
                               "total_error_percent": 100 * (estimates["total_estimated_bytes"]
                                                             - sum(actual)) / sum(actual)}}


if __name__ == "__main__":
    print(json.dumps(check(sys.argv[1]), indent=2))
