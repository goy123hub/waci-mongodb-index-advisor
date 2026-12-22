"""Step 1. Count logical booking operations from one training run."""

from collections import Counter
from random import Random
from uuid import uuid4

from pymongo import MongoClient


def read_shape(command):
    """Keep filter operators and ordered sort keys, ignoring literal values."""
    if "find" in command:
        predicates = command.get("filter", {})
        sort = command.get("sort", {})
        kind = "find"
    else:
        # Q6 uses the initial match to find bookings before grouping them.
        predicates = command["pipeline"][0]["$match"]
        sort = {}
        kind = "aggregate"

    fields = []
    for field, value in predicates.items():
        if field.startswith("$"):
            raise ValueError(f"Unsupported logical operator {field}")
        operators = sorted(value) if isinstance(value, dict) else ["$eq"]
        fields.append((field, tuple(operators)))
    return kind, tuple(fields), tuple(sort.items())


def summarize(entries):
    counts = Counter()
    first_order = {}
    labels = {}
    open_checkouts = 0
    writes = {"W1": 0, "W2": 0, "W3": 0}
    for entry in entries:
        op = entry["op"]
        command = entry["command"]
        if entry.get("errCode") or "$truncated" in command:
            raise ValueError("Failed or incomplete profiler entry")
        if op == "getmore" or "killCursors" in command:
            continue  # Cursor management belongs to the original read.
        if op == "query" or (op == "command" and "aggregate" in command):
            kind, fields, sort = read_shape(command)
            # Group reordered filters together, but keep the first order for the ESR ablation.
            key = (kind, tuple(sorted(fields)), sort)
            first_order.setdefault(key, fields)
            label = command.get("comment")
            if labels.setdefault(key, label) != label:
                raise ValueError("Different query IDs produced the same shape")
            counts[key] += 1
        elif op == "insert":
            writes["W1"] += entry["ninserted"]
        elif op == "update":
            changes = command["u"]["$set"]
            changed = set(changes)
            if changed == {"status"} and changes["status"] == "cancelled":
                writes["W2"] += 1
            elif changes.get("status") == "completed" and changed in (
                    {"status"}, {"status", "dateTo", "totalPrice"}):
                if "dateTo" in changed:
                    open_checkouts += 1
                writes["W3"] += 1
            else:
                raise ValueError(f"Unexpected update fields {changed}")
        else:
            raise ValueError(f"Unexpected operation {op} {list(command)}")

    total = sum(counts.values())
    if not total:
        raise ValueError("No reads captured")
    shapes = []
    for key, count in counts.most_common():
        kind, _, sort = key
        fields = first_order[key]
        shapes.append({"query": labels[key], "kind": kind, "filter": dict(fields), "sort": sort,
                       "count": count, "frequency": count / total})
    return {"reads": total, "shapes": shapes, "writes": writes, "open_checkouts": open_checkouts}


def collect(db, app_uri, collection, run_once, training_seed, timed_seed, operations):
    """Use the advisor's database handle and a separate client for workload writes."""
    if training_seed == timed_seed:
        raise ValueError("Training and timed query seeds must differ")
    if not 1 <= operations <= 4000:
        raise ValueError("Expected 1 to 4000 operations")

    indexes = db[collection].index_information()
    fixed = indexes.get("uniq_hotel_guest_dateFrom", {})
    key = [("hotelNo", 1), ("guestNo", 1), ("dateFrom", 1)]
    if (set(indexes) != {"_id_", "uniq_hotel_guest_dateFrom"}
            or fixed.get("key") != key or not fixed.get("unique")):
        raise ValueError("Training requires exactly the two fixed indexes")

    previous = db.command("profile", -1)
    if previous["was"] != 0:
        raise RuntimeError("Another profiling session is active")

    # Restrict recording to this client. Old entries stay in system.profile.
    tag = "waci-" + uuid4().hex
    scope = {"ns": db[collection].full_name, "appName": tag}
    with MongoClient(app_uri, appname=tag) as app:
        record = scope.copy()
        record["op"] = {"$ne": "getmore"}
        record["command.killCursors"] = {"$exists": False}
        db.command("profile", 2, filter=record)
        try:
            run_once(app[db.name][collection], Random(training_seed))
        finally:
            db.command("profile", 0, filter=previous.get("filter", "unset"))

    report = summarize(db["system.profile"].find(scope))
    if report["reads"] + sum(report["writes"].values()) != operations:
        raise RuntimeError("Incomplete or unexpected profile. Check the capped log and runner.")
    report.update(collection=collection, training_seed=training_seed, timed_seed=timed_seed)
    return report
