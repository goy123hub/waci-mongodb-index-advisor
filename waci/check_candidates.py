"""Check Step 2 on a disposable 100k collection, never the benchmark server."""

import json
import sys
from pathlib import Path

from .candidates import candidates, propose
from .smoke import fresh_database
from .workload import READ_PERCENT


def check(server):
    reports = {}
    for mix in READ_PERCENT:
        path = Path(f"results/training/100k-{mix}-2103.json")
        reports[mix] = json.loads(path.read_text())

    with fresh_database(server, 27646) as (db, _):
        collection = db.bookings_100k
        result = propose(collection, reports["read-heavy"])
        shares = result["q4"]["matching_share"]
        rows = result["candidates"]
        assert sum(row["total"] for row in result["q4"]["counts_by_city"].values()) == 100000
        assert len(rows) == 8
        for report in reports.values():
            assert candidates(report["shapes"], shares) == rows
            for shape in report["shapes"]:
                sort = dict(shape["sort"])
                fields = dict.fromkeys(list(shape["filter"]) + list(sort))
                original = tuple((field, sort.get(field, 1)) for field in fields)
                row = next(row for row in rows if shape["query"] in row["queries"])
                assert original == row["keys"], shape["query"]

        # Only the disposable test builds indexes. The advisor merely proposes keys.
        for row in rows:
            name = collection.create_index(list(row["keys"]))
            assert collection.index_information()[name]["key"] == list(row["keys"])
        result["verification"] = {
            "mongodb": db.client.server_info()["version"],
            "checked_mixes": list(reports),
            "same_keys_as_query_order": True,
            "indexes_built_on_temporary_copy": len(rows),
        }
        return result


if __name__ == "__main__":
    print(json.dumps(check(sys.argv[1]), indent=2))
