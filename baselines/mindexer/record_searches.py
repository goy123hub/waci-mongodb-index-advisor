import argparse
import random
import sys
from pathlib import Path

from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "harness"))
import queries

sizes_to_collections = {
    "100k": "bookings_100k",
    "500k": "bookings_500k",
    "1000k": "bookings_1000k",
}

parser = argparse.ArgumentParser(description="Log the searches so mindexer can read them.")
parser.add_argument("--size", required=True, choices=list(sizes_to_collections))
parser.add_argument("--searches", type=int, default=1000)
args = parser.parse_args()

client = MongoClient("mongodb://localhost:27017")
db = client["hotelbench"]
collection_name = sizes_to_collections[args.size]
bookings = db[collection_name]

queries.load_from(bookings)
picker = random.Random(2102)
names = list(queries.search_shares)
shares = list(queries.search_shares.values())
planned = []
for i in range(args.searches):
    name = picker.choices(names, shares)[0]
    planned.append(queries.searches[name](picker))

db.command("profile", 0)
db["system.profile"].drop()
db.create_collection("system.profile", capped=True, size=50_000_000)
db.command("profile", 2, filter={"ns": "hotelbench." + collection_name})

for search in planned:
    queries.run_search(bookings, search)

db.command("profile", 0)

logged = db["system.profile"].count_documents({"ns": "hotelbench." + collection_name, "op": "query"})
print("Logged", logged, "find searches on", collection_name)
