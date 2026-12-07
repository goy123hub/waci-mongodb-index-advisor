import math
import time

from pymongo import MongoClient

# connect to mongodb on my laptop and open the hotelbench database
client = MongoClient("mongodb://localhost:27017")
db = client["hotelbench"]

collection_name = "bookings_100k"

# stop here if the collection isn't there, no point carrying on
if collection_name not in db.list_collection_names():
    print("Collection not found:", collection_name)
    exit()

bookings = db[collection_name]

#quick look at what we're working with
print("Collection:", collection_name)
print("Number of bookings:", bookings.count_documents({}))
print("Indexes:", list(bookings.index_information()))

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
# e.g. p95 out of 100 times = the 95th one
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
