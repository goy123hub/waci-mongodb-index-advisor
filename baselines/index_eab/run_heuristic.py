import argparse
import getpass
import json
import os
import sys
import time
import types
from pathlib import Path

if os.environ.get("PYTHONHASHSEED") != "2102":
    os.environ["PYTHONHASHSEED"] = "2102"
    os.execv(sys.executable, [sys.executable] + sys.argv)

here = Path(__file__).parent

parser = argparse.ArgumentParser()
parser.add_argument("--algo", choices=["drop", "auto_admin", "db2advis", "relaxation"], required=True)
parser.add_argument("--size", choices=["100k", "500k", "1000k"], default="100k")
parser.add_argument("--pg-db", default="hotelbench")
parser.add_argument("--max-width", type=int, default=2)
parser.add_argument("--constraint", choices=["storage", "number"], default="storage")
parser.add_argument("--max-indexes", type=int, default=None)
parser.add_argument("--eab-repo", default=str(here.parents[2] / "tools" / "indexeab-src" / "Index_EAB-main"))
parser.add_argument("--out", required=True)
args = parser.parse_args()

sys.modules["psqlparse"] = types.ModuleType("psqlparse")
sys.path.insert(0, args.eab_repo)

from index_advisor_selector.index_selection.heu_selection.heu_algos.auto_admin_algorithm import AutoAdminAlgorithm
from index_advisor_selector.index_selection.heu_selection.heu_algos.db2advis_algorithm import DB2AdvisAlgorithm
from index_advisor_selector.index_selection.heu_selection.heu_algos.drop_algorithm import DropAlgorithm
from index_advisor_selector.index_selection.heu_selection.heu_algos.relaxation_algorithm import RelaxationAlgorithm
from index_advisor_selector.index_selection.heu_selection.heu_utils.heu_com import read_row_query
from index_advisor_selector.index_selection.heu_selection.heu_utils.postgres_dbms import PostgresDatabaseConnector
from index_advisor_selector.index_selection.heu_selection.heu_utils.workload import Workload, Table, Column

table_name = "bookings_" + args.size

fields = ["hotelNo", "roomNo", "guestNo", "dateFrom", "dateTo", "hotelName", "city", "stars",
          "roomType", "price", "guestName", "status", "numGuests", "totalPrice", "bookingDate"]
mongo_name = {field.lower(): field for field in fields}

table = Table(table_name)
columns = []
for field in fields:
    column = Column(field.lower())
    table.add_column(column)
    columns.append(column)

sql_searches = json.loads((here / "q1_q8_100k.json").read_text())
for search in sql_searches:
    search[1] = search[1].replace("bookings_100k", table_name)
workload = Workload(read_row_query(sql_searches, {}, columns, type="", varying_frequencies=True))

config_file = Path(args.eab_repo) / "configuration_loader" / "index_advisor" / "heu_run_conf" / f"{args.algo}_config.json"
parameters = json.loads(config_file.read_text())["algorithms"][0]["parameters"]
parameters["max_index_width"] = args.max_width
parameters["constraint"] = args.constraint
if args.max_indexes is not None:
    parameters["max_indexes"] = args.max_indexes
print("settings:", parameters)

connector = PostgresDatabaseConnector(None, autocommit=True, host="localhost", port=5432,
                                      db_name=args.pg_db, user=getpass.getuser(), password="")
connector.drop_hypo_indexes()
algorithms = {"drop": DropAlgorithm, "auto_admin": AutoAdminAlgorithm, "db2advis": DB2AdvisAlgorithm,
              "relaxation": RelaxationAlgorithm}
advisor = algorithms[args.algo](connector, parameters, False, None, False, None)

start = time.perf_counter()
indexes = advisor.calculate_best_indexes(workload, columns=columns)
advisor_time = time.perf_counter() - start

picked = []
for index in sorted(indexes):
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
