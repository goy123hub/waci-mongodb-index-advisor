import argparse
import csv
import json
import math
import os
import random
import statistics
import time
from datetime import datetime, timedelta

from pymongo import MongoClient

# connect to mongodb on my laptop and open the hotelbench database
client = MongoClient("mongodb://localhost:27017")
db = client["hotelbench"]

# the three sizes and which collection each one means
sizes_to_collections = {
    "100k": "bookings_100k",
    "500k": "bookings_500k",
    "1000k": "bookings_1000k",
}

workloads = {
    "read-heavy": 0.95,
    "mixed": 0.50,
    "write-heavy": 0.20,
}

search_shares = {
    "Q1 my bookings": 20,
    "Q2 arrivals next week": 10,
    "Q3 cancelled in a month": 5,
    "Q4 4-star+ under 150": 15,
    "Q5 checked in now": 15,
    "Q6 revenue per city": 2,
    "Q7 cheapest family rooms": 28,
    "Q8 booked recently": 5,
}

write_shares = {
    "W1 add": 60,
    "W2 cancel": 25,
    "W3 check out": 15,
}

# read what the person typed after "python harness/run.py"
parser = argparse.ArgumentParser(description="Test one set of indexes on the hotel bookings.")
parser.add_argument("--size", required=True, choices=list(sizes_to_collections))
parser.add_argument("--workload", required=True, choices=list(workloads))
parser.add_argument("--indexes", required=True, help="json file with the indexes to test")
parser.add_argument("--advisor-time", type=float, default=None,
                    help="seconds the advisor took to pick the indexes")
parser.add_argument("--runs", type=int, default=3, help="runs that count, after 1 warm-up")
parser.add_argument("--ops", type=int, default=2000, help="searches + writes in one run (max 4000 at 100k)")
args = parser.parse_args()

collection_name = sizes_to_collections[args.size]
index_file = args.indexes

# 1 warm-up that will not count, then this many runs that do
timed_runs = args.runs

# where the results go, one new row per test
results_file = "results/summary.csv"

# these two always stay, we never drop them
fixed_indexes = ["_id_", "uniq_hotel_guest_dateFrom"]

# every index we make gets a name starting with this, so we know which ones are ours
our_prefix = "harness_"

# stop here if the collection isn't there, no point carrying on
if collection_name not in db.list_collection_names():
    print("Collection not found:", collection_name)
    exit()

bookings = db[collection_name]

#quick look at what we're working with
print("Collection:", collection_name)
print("Number of bookings:", bookings.count_documents({}))
print("Indexes:", list(bookings.index_information()))


# drop only the indexes we made before, never the fixed ones
# if there's an index we don't know about, stop, because it would make the test unfair
def drop_our_indexes():
    for name in bookings.index_information():
        if name in fixed_indexes:
            continue
        if name.startswith(our_prefix):
            bookings.drop_index(name)
        else:
            print("Found an index we didn't make:", name)
            print("Remove it yourself first, then run again.")
            exit()


# turns [["city", 1], ["status", 1]] into "harness_city_1_status_1"
def make_index_name(fields):
    parts = []
    for field, direction in fields:
        parts.append(field + "_" + str(direction))
    return our_prefix + "_".join(parts)


# asks mongodb how big each index is, in bytes
def get_index_sizes():
    stats = bookings.aggregate([{"$collStats": {"storageStats": {}}}]).next()
    return stats["storageStats"]["indexSizes"]


# read the list of indexes we want to test from the json file
with open(index_file) as f:
    index_set = json.load(f)

print()
print("Index set:", index_set["name"])

# start clean, then build each index and time how long it takes
drop_our_indexes()

build_times = {}
for fields in index_set["indexes"]:
    name = make_index_name(fields)
    start = time.perf_counter()
    bookings.create_index(fields, name=name)
    end = time.perf_counter()
    build_times[name] = end - start

# show how long each one took and how much space it uses
sizes = get_index_sizes()
total_index_mb = 0
for name in build_times:
    megabytes = sizes[name] / 1_000_000
    total_index_mb += megabytes
    print("Built", name, "in", round(build_times[name], 2), "s, size", round(megabytes, 2), "MB")

print("Indexes now:", list(bookings.index_information()))


# sort the times from fastest to slowest and pick the one at that percent
# example = p95 out of 100 times = the 95th one
def percentile(values, percent):
    ordered = sorted(values)
    position = math.ceil(len(ordered) * percent / 100) - 1
    return ordered[position]


# ---------------- what one run does ----------------

cities = [
    "London", "Edinburgh", "Manchester", "Liverpool", "Glasgow",
    "Birmingham", "Cambridge", "Oxford", "Bristol", "Brighton",
    "York", "Bath", "Cardiff", "Inverness", "Leeds",
    "Newcastle upon Tyne", "Nottingham", "Crawley", "Canterbury", "Aberdeen",
]
city_weights = [1 / (rank ** 0.99) for rank in range(1, len(cities) + 1)]

hotels_in_city = {}
for row in bookings.aggregate([{"$group": {"_id": {"city": "$city", "hotelNo": "$hotelNo"}}}]):
    hotels_in_city.setdefault(row["_id"]["city"], []).append(row["_id"]["hotelNo"])
for city in hotels_in_city:
    hotels_in_city[city].sort()

highest_guest = bookings.find_one(sort=[("guestNo", -1)])["guestNo"]


def pick_city(rng):
    return rng.choices(cities, city_weights)[0]


def pick_hotel(rng):
    return rng.choice(hotels_in_city[pick_city(rng)])


def q1_my_bookings(rng):
    return {"filter": {"guestNo": rng.randint(1, highest_guest)},
            "sort": [("dateFrom", -1)]}


def q2_arrivals_next_week(rng):
    return {"filter": {"hotelNo": pick_hotel(rng), "status": "confirmed",
                       "dateFrom": {"$gt": datetime(2026, 12, 4), "$lte": datetime(2026, 12, 11)}},
            "sort": [("dateFrom", 1)]}


def q3_cancelled_in_month(rng):
    month = rng.randrange(36)
    start = datetime(2024 + month // 12, month % 12 + 1, 1)
    month += 1
    end = datetime(2024 + month // 12, month % 12 + 1, 1)
    return {"filter": {"city": pick_city(rng), "status": "cancelled",
                       "dateFrom": {"$gte": start, "$lt": end}}}


def q4_good_hotels_under_150(rng):
    return {"filter": {"city": pick_city(rng), "stars": {"$gte": 4}, "price": {"$lt": 150}}}


def q5_checked_in_now(rng):
    return {"filter": {"hotelNo": pick_hotel(rng), "status": "checked-in"},
            "sort": [("roomNo", 1)]}


def q6_revenue_per_city(rng):
    return {"pipeline": [
        {"$match": {"status": {"$in": ["completed", "checked-in"]},
                    "dateFrom": {"$gte": datetime(2026, 1, 1), "$lt": datetime(2027, 1, 1)}}},
        {"$group": {"_id": "$city", "revenue": {"$sum": "$totalPrice"}}},
    ]}


def q7_cheapest_family_rooms(rng):
    return {"filter": {"city": pick_city(rng), "roomType": "F", "numGuests": 4},
            "sort": [("price", 1)], "limit": 20}


def q8_booked_recently(rng):
    first_day = datetime(2024, 1, 3)
    day = first_day + timedelta(days=rng.randint(0, (datetime(2026, 12, 4) - first_day).days))
    return {"filter": {"bookingDate": {"$gte": day - timedelta(days=2), "$lte": day}},
            "sort": [("bookingDate", -1)]}


searches = {
    "Q1 my bookings": q1_my_bookings,
    "Q2 arrivals next week": q2_arrivals_next_week,
    "Q3 cancelled in a month": q3_cancelled_in_month,
    "Q4 4-star+ under 150": q4_good_hotels_under_150,
    "Q5 checked in now": q5_checked_in_now,
    "Q6 revenue per city": q6_revenue_per_city,
    "Q7 cheapest family rooms": q7_cheapest_family_rooms,
    "Q8 booked recently": q8_booked_recently,
}


def run_search(search):
    if "pipeline" in search:
        return list(bookings.aggregate(search["pipeline"]))
    cursor = bookings.find(search["filter"])
    if "sort" in search:
        cursor = cursor.sort(search["sort"])
    if "limit" in search:
        cursor = cursor.limit(search["limit"])
    return list(cursor)


def explain_search(search):
    if "pipeline" in search:
        report = db.command("explain", {"aggregate": collection_name, "pipeline": search["pipeline"], "cursor": {}},
                            verbosity="executionStats")
        if "stages" in report:
            report = report["stages"][0]["$cursor"]
        return report
    cursor = bookings.find(search["filter"])
    if "sort" in search:
        cursor = cursor.sort(search["sort"])
    if "limit" in search:
        cursor = cursor.limit(search["limit"])
    return cursor.explain()


# ask mongodb how it did each search: how many bookings it looked at,
# how many it gave back, and which index it used
# this doesn't change between runs, so we only do it once
print()
print("How much work each search does:")
search_work = {}
for search_name, make_search in searches.items():
    report = explain_search(make_search(random.Random(2102)))
    looked_at = report["executionStats"]["totalDocsExamined"]
    returned = report["executionStats"]["nReturned"]

    plan = str(report["queryPlanner"]["winningPlan"])
    used = [name for name in bookings.index_information() if "'" + name + "'" in plan]
    if used:
        index_used = " + ".join(used)
    else:
        index_used = "none, read every booking"

    search_work[search_name] = {"looked at": looked_at, "returned": returned, "index used": index_used}
    print(" ", search_name, "- looked at", looked_at, "returned", returned, "- index:", index_used)

# test bookings get guest numbers from here up, real guests only go up to 940,000
test_guest_start = 10_000_000

# the generator's fixed "today", used when a guest checks out
today = datetime(2026, 12, 4)
last_day = datetime(2026, 12, 31)

unique_key = [("hotelNo", 1), ("guestNo", 1), ("dateFrom", 1)]

night_bands = [(1, 1, 20), (2, 2, 30), (3, 3, 20), (4, 7, 25), (8, 14, 5)]
guests_per_room = {"S": (1, 1), "D": (1, 2), "T": (1, 2), "F": (2, 4), "X": (1, 4)}

rooms_in_hotel = {}
for row in bookings.aggregate([{"$group": {
        "_id": {"hotelNo": "$hotelNo", "roomNo": "$roomNo"},
        "hotelName": {"$first": "$hotelName"}, "city": {"$first": "$city"},
        "stars": {"$first": "$stars"}, "roomType": {"$first": "$roomType"},
        "price": {"$first": "$price"}}}]):
    rooms_in_hotel.setdefault(row["_id"]["hotelNo"], []).append(row)
for hotel in rooms_in_hotel:
    rooms_in_hotel[hotel].sort(key=lambda room: room["_id"]["roomNo"])


def key_of(booking):
    return {"hotelNo": booking["hotelNo"], "guestNo": booking["guestNo"], "dateFrom": booking["dateFrom"]}


def make_new_booking(rng, guest_no):
    room = rng.choice(rooms_in_hotel[pick_hotel(rng)])
    low, high, share = rng.choices(night_bands, [band[2] for band in night_bands])[0]
    nights = rng.randint(low, high)
    date_from = today + timedelta(days=rng.randint(1, (last_day - today).days))
    fewest, most = guests_per_room[room["roomType"]]
    return {
        "hotelNo": room["_id"]["hotelNo"], "roomNo": room["_id"]["roomNo"], "guestNo": guest_no,
        "dateFrom": date_from, "dateTo": date_from + timedelta(days=nights),
        "hotelName": room["hotelName"], "city": room["city"], "stars": room["stars"],
        "roomType": room["roomType"], "price": room["price"], "guestName": "Test Guest",
        "status": "confirmed", "numGuests": rng.randint(fewest, most),
        "totalPrice": room["price"] * nights, "bookingDate": today,
    }


def check_out_changes(booking):
    changes = {"status": "completed"}
    if booking["dateTo"] is None:
        nights = max(1, (today - booking["dateFrom"]).days)
        changes["dateTo"] = today
        changes["totalPrice"] = booking["price"] * nights
    return changes


plan_picker = random.Random(2102)
cancel_pool = plan_picker.sample(list(bookings.find({"status": "confirmed"}).sort(unique_key)),
                                 bookings.count_documents({"status": "confirmed"}))
check_out_pool = plan_picker.sample(list(bookings.find({"status": "checked-in"}).sort(unique_key)),
                                    bookings.count_documents({"status": "checked-in"}))

plan = []
changed_bookings = []
next_guest = test_guest_start
read_share = workloads[args.workload]

for i in range(args.ops):
    if plan_picker.random() < read_share:
        name = plan_picker.choices(list(search_shares), list(search_shares.values()))[0]
        plan.append((name, searches[name](plan_picker)))
    else:
        name = plan_picker.choices(list(write_shares), list(write_shares.values()))[0]
        if name == "W1 add":
            plan.append((name, make_new_booking(plan_picker, next_guest)))
            next_guest += 1
        else:
            pool = cancel_pool if name == "W2 cancel" else check_out_pool
            if not pool:
                print("Not enough bookings left for", name, "- run again with a smaller --ops")
                exit()
            booking = pool.pop()
            changed_bookings.append(booking)
            if name == "W2 cancel":
                changes = {"status": "cancelled"}
            else:
                changes = check_out_changes(booking)
            plan.append((name, {"filter": key_of(booking), "changes": changes}))

print()
print("Plan:", len(plan), "operations,", round(100 * read_share), "% searches")


# a few numbers that tell us if the data is the same as before
def data_check():
    return {
        "total": bookings.count_documents({}),
        "cancelled": bookings.count_documents({"status": "cancelled"}),
        "confirmed": bookings.count_documents({"status": "confirmed"}),
        "checked-in": bookings.count_documents({"status": "checked-in"}),
        "still staying": bookings.count_documents({"dateTo": None}),
    }


# remembe things looked before we touch anything
before = data_check()


def summary_numbers(op_times):
    if not op_times:
        return None, None, None
    return sum(op_times) / len(op_times), percentile(op_times, 95), percentile(op_times, 99)


# does all the searches and writes once, times each one, then undoes the writes
def one_run():
    times = {name: [] for name in list(search_shares) + list(write_shares)}
    run_start = time.perf_counter()

    for name, details in plan:
        if name == "W1 add":
            details = dict(details)

        start = time.perf_counter() #start the stopwatch
        if name in searches:
            run_search(details) #do the query
        elif name == "W1 add":
            bookings.insert_one(details)
        else:
            bookings.update_one(details["filter"], {"$set": details["changes"]})
        end = time.perf_counter() #end the stopwatch

        milliseconds = (end - start) * 1000 #calculate time taken and convert to ms
        times[name].append(milliseconds)

    run_seconds = time.perf_counter() - run_start

    # undo everything: delete the test bookings and put the changed ones back how they were
    bookings.delete_many({"guestNo": {"$gte": test_guest_start}})
    for booking in changed_bookings:
        bookings.replace_one({"_id": booking["_id"]}, booking)

    if data_check() != before:
        print("Data is not the same as before, something went wrong with the undo!")
        exit()

    numbers = {"throughput (ops/s)": len(plan) / run_seconds}
    groups = {
        "all searches": [t for name in search_shares for t in times[name]],
        "all writes": [t for name in write_shares for t in times[name]],
    }
    groups.update(times)
    for name, op_times in groups.items():
        average, p95, p99 = summary_numbers(op_times)
        numbers[name + " count"] = len(op_times)
        numbers[name + " avg (ms)"] = average
        numbers[name + " p95 (ms)"] = p95
        numbers[name + " p99 (ms)"] = p99
    return numbers


# ---------------- warm-up, then the runs that count ----------------

# the first run just wakes everything up (loads data into memory), we throw it away
print()
print("Warm-up run...")
one_run()

all_runs = []
for run in range(1, timed_runs + 1):
    print("Run", run, "of", timed_runs, "...")
    all_runs.append(one_run())

print("Data is back to how it was after every run.")


# ---------------- average of the 3 runs, and save it ----------------

# one row for the results file: what we tested, then mean and std of every number
row = {
    "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
    "collection": collection_name,
    "workload": args.workload,
    "index set": index_set["name"],
    "advisor time (s)": args.advisor_time if args.advisor_time is not None else "",
    "operations per run": len(plan),
    "number of indexes": len(build_times),
    "build time (s)": round(sum(build_times.values()), 3),
    "index size (MB)": round(total_index_mb, 3),
}

# how much work each search did, from the explain part
for search_name, work in search_work.items():
    row[search_name + " looked at"] = work["looked at"]
    row[search_name + " returned"] = work["returned"]
    row[search_name + " index used"] = work["index used"]

#print all results
print()
print("Results over", timed_runs, "runs (mean ± std):")
for key in all_runs[0]:
    values = [numbers[key] for numbers in all_runs]
    if None in values:
        row[key + " mean"] = ""
        row[key + " std"] = ""
        continue
    mean = statistics.mean(values)
    std = statistics.stdev(values) if len(values) > 1 else 0
    print(" ", key, ":", round(mean, 2), "±", round(std, 2))
    row[key + " mean"] = round(mean, 3)
    row[key + " std"] = round(std, 3)

# add the row to the csv, and write the column names first if the file is new
os.makedirs("results", exist_ok=True)
file_is_new = not os.path.exists(results_file)
with open(results_file, "a", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(row))
    if file_is_new:
        writer.writeheader()
    writer.writerow(row)

print()
print("Saved to", results_file)

# tidy up so the collection is back to just the two fixed indexes
drop_our_indexes()
print()
print("Cleaned up, indexes now:", list(bookings.index_information()))
