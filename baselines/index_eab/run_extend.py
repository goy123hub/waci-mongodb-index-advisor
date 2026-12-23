import argparse
import json
import os
import sys
import time
from pathlib import Path

if os.environ.get("PYTHONHASHSEED") != "2102":
    os.environ["PYTHONHASHSEED"] = "2102"
    os.execv(sys.executable, [sys.executable] + sys.argv)

from index_eab.eab_utils.common_utils import get_columns_from_schema, read_row_query
from index_eab.eab_utils.postgres_dbms import PostgresDatabaseConnector
from index_eab.eab_utils.workload import Workload
from index_eab.index_advisor.extend_algorithm import ExtendAlgorithm

parser = argparse.ArgumentParser()
parser.add_argument("--size", choices=["100k", "500k", "1000k"], default="100k")
parser.add_argument("--pg-db", default="hotelbench")
parser.add_argument("--budget-mb", type=float, default=500)
parser.add_argument("--max-width", type=int, default=2)
parser.add_argument("--out", required=True)
args = parser.parse_args()

here = Path(__file__).parent
table = "bookings_" + args.size

fields = ["hotelNo", "roomNo", "guestNo", "dateFrom", "dateTo", "hotelName", "city", "stars",
          "roomType", "price", "guestName", "status", "numGuests", "totalPrice", "bookingDate"]
mongo_name = {field.lower(): field for field in fields}

schema = [{"table": table, "columns": [{"name": field.lower()} for field in fields]}]
_, columns = get_columns_from_schema(schema)

sql_searches = json.loads((here / "q1_q8_100k.json").read_text())
for search in sql_searches:
    search[1] = search[1].replace("bookings_100k", table)
workload = Workload(read_row_query(sql_searches, columns, varying_frequencies=True))

connector = PostgresDatabaseConnector(autocommit=True, host="localhost", db_name=args.pg_db)
config = {"budget_MB": args.budget_mb, "max_index_width": args.max_width, "max_indexes": 5,
          "constraint": "storage"}
advisor = ExtendAlgorithm(connector, config)

start = time.perf_counter()
indexes = advisor.calculate_best_indexes(workload, columns=columns)
advisor_time = time.perf_counter() - start

picked = []
for index in indexes:
    picked.append([[mongo_name[column.name], 1] for column in index.columns])
    print(index)

index_lines = ",\n".join("    " + json.dumps(index) for index in picked)
Path(args.out).write_text(
    "{\n"
    f'  "name": "{Path(args.out).stem}",\n'
    f'  "advisor_time_s": {round(advisor_time, 2)},\n'
    '  "indexes": [\n' + index_lines + "\n  ]\n}\n"
)
print(len(picked), "indexes,", round(advisor_time, 2), "s, saved to", args.out)
