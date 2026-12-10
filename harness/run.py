import json
import math
import random
import time
from datetime import datetime

from pymongo import MongoClient

# connect to mongodb on my laptop and open the hotelbench database
client = MongoClient("mongodb://localhost:27017")
db = client["hotelbench"]

collection_name = "bookings_100k"
index_file = "indexsets/example.json"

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
for name in build_times:
    megabytes = sizes[name] / 1_000_000
    print("Built", name, "in", round(build_times[name], 2), "s, size", round(megabytes, 2), "MB")

print("Indexes now:", list(bookings.index_information()))

#the search we want to time, and how many times to run it
search = {"city": "London", "status": "confirmed"}
repeats = 100

# every time we measure goes in here
times = []

for i in range(repeats):
    start = time.perf_counter() #start the stopwatch
    results = list(bookings.find(search)) #do the query
    end = time.perf_counter() #end the stopwatch

    milliseconds = (end - start) * 1000 #calculate time taken and convert to ms
    times.append(milliseconds)


# sort the times from fastest to slowest and pick the one at that percent
# example = p95 out of 100 times = the 95th one
def percentile(values, percent):
    ordered = sorted(values)
    position = math.ceil(len(ordered) * percent / 100) - 1
    return ordered[position]


# average of all runs, plus how slow the slowest 5% and 1% were
average = sum(times) / len(times)
p95 = percentile(times, 95)
p99 = percentile(times, 99)

#print all results
print()
print("Search:", search)
print("Bookings found:", len(results))
print("Repeated:", repeats, "times")
print("Average:", round(average, 2), "ms")
print("p95:", round(p95, 2), "ms")
print("p99:", round(p99, 2), "ms")
print("Fastest:", round(min(times), 2), "ms")
print("Slowest:", round(max(times), 2), "ms")


# ---------------- writes ----------------

# how many of each write to do
writes_each = 30

# test bookings get guest numbers from here up, real guests only go up to 940,000
test_guest_start = 10_000_000

# the generator's fixed "today", used when a guest checks out
today = datetime(2026, 12, 4)

# same seed = same bookings picked every time, so every test is the same
picker = random.Random(2102)

unique_key = [("hotelNo", 1), ("guestNo", 1), ("dateFrom", 1)]


# a few numbers that tell us if the data is the same as before
def data_check():
    return {
        "total": bookings.count_documents({}),
        "cancelled": bookings.count_documents({"status": "cancelled"}),
        "confirmed": bookings.count_documents({"status": "confirmed"}),
        "still staying": bookings.count_documents({"dateTo": None}),
    }


# pick the bookings we're going to change
confirmed = list(bookings.find({"status": "confirmed"}).sort(unique_key))
staying = list(bookings.find({"dateTo": None}).sort(unique_key))

to_add = picker.sample(confirmed, writes_each)
to_cancel = picker.sample(confirmed, writes_each)
to_check_out = picker.sample(staying, writes_each)

# remembe things looked before we touch anything
before = data_check()

# W1: add a new booking, copied from a real one but with a test guest
add_times = []
for i, booking in enumerate(to_add):
    new_booking = dict(booking)
    del new_booking["_id"]
    new_booking["guestNo"] = test_guest_start + i
    new_booking["guestName"] = "Test Guest"

    start = time.perf_counter()
    bookings.insert_one(new_booking)
    end = time.perf_counter()
    add_times.append((end - start) * 1000)

# W2: cancel a confirmed booking
cancel_times = []
for booking in to_cancel:
    start = time.perf_counter()
    bookings.update_one({"_id": booking["_id"]}, {"$set": {"status": "cancelled"}})
    end = time.perf_counter()
    cancel_times.append((end - start) * 1000)

# W3: a guest who is still staying checks out today
check_out_times = []
for booking in to_check_out:
    nights = max(1, (today - booking["dateFrom"]).days)
    changes = {"dateTo": today, "status": "completed", "totalPrice": booking["price"] * nights}

    start = time.perf_counter()
    bookings.update_one({"_id": booking["_id"]}, {"$set": changes})
    end = time.perf_counter()
    check_out_times.append((end - start) * 1000)

print()
for name, write_times in [("W1 add", add_times), ("W2 cancel", cancel_times), ("W3 check out", check_out_times)]:
    print(name, "- average:", round(sum(write_times) / len(write_times), 2), "ms,",
          "p95:", round(percentile(write_times, 95), 2), "ms,",
          "p99:", round(percentile(write_times, 99), 2), "ms")

# undo everything: delete the test bookings and put the changed ones back how they were
bookings.delete_many({"guestNo": {"$gte": test_guest_start}})
for booking in to_cancel + to_check_out:
    bookings.replace_one({"_id": booking["_id"]}, booking)

after = data_check()
print()
print("Before writes:", before)
print("After undo:   ", after)
if before != after:
    print("Data is not the same as before, something went wrong with the undo!")
    exit()
print("Data is back to how it was.")

# tidy up so the collection is back to just the two fixed indexes
drop_our_indexes()
print()
print("Cleaned up, indexes now:", list(bookings.index_information()))
