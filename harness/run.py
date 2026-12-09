import json
import math
import time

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

# tidy up so the collection is back to just the two fixed indexes
drop_our_indexes()
print()
print("Cleaned up, indexes now:", list(bookings.index_information()))
