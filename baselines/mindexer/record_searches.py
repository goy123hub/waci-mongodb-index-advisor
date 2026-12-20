import argparse
from datetime import datetime

from pymongo import MongoClient

sizes_to_collections = {
    "100k": "bookings_100k",
    "500k": "bookings_500k",
    "1000k": "bookings_1000k",
}

searches = {
    "S1 city confirmed": {"city": "London", "status": "confirmed"},
    "S2 one guest": {"guestNo": 58400},
    "S3 5-star week": {"stars": 5, "dateFrom": {"$gte": datetime(2026, 7, 1), "$lt": datetime(2026, 7, 8)}},
}

parser = argparse.ArgumentParser(description="Log the searches so mindexer can read them.")
parser.add_argument("--size", required=True, choices=list(sizes_to_collections))
parser.add_argument("--each", type=int, default=10)
args = parser.parse_args()

client = MongoClient("mongodb://localhost:27017")
db = client["hotelbench"]
collection_name = sizes_to_collections[args.size]
bookings = db[collection_name]

db.command("profile", 0)
db["system.profile"].drop()
db.command("profile", 2, filter={"op": "query", "ns": "hotelbench." + collection_name})

for search_name, search in searches.items():
    for i in range(args.each):
        list(bookings.find(search))

db.command("profile", 0)

logged = db["system.profile"].count_documents({"ns": "hotelbench." + collection_name, "op": "query"})
print("Logged", logged, "searches on", collection_name)
