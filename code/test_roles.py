"""
Check that appUser and advisorAdmin can do what they should, and nothing more.

Starts a separate, temporary MongoDB with access control ON (its own port and
folder), loads 2,000 bookings, tries each action, then shuts it down and removes
it. Your normal MongoDB on port 27017 is never touched.

Usage:
  python test_roles.py --mongod "C:/Program Files/MongoDB/Server/9.0/bin/mongod.exe"
"""

import argparse
import secrets
import subprocess
import tempfile
from datetime import date

from pymongo import MongoClient
from pymongo.errors import OperationFailure

from create_roles import DB, SAMPLE_DB, create_roles_and_users
from generate_bookings import DEFAULT_SEED, DEFAULT_TODAY, generate, load_into_mongo

COLL = "bookings_test"
UNAUTHORIZED = 13


def attempt(action):
    """Return 'allowed' or 'denied'. Any other error is a real failure."""
    try:
        action()
        return "allowed"
    except OperationFailure as e:
        if e.code == UNAUTHORIZED:
            return "denied"
        raise


def run_checks(connect, pw):
    app = connect("appUser", pw["appUser"])[DB]
    adv_client = connect("advisorAdmin", pw["advisorAdmin"])
    adv, sample = adv_client[DB], adv_client[SAMPLE_DB]
    rw = connect("builtinUser", pw["builtinUser"])[DB]

    new = app[COLL].find_one({}, {"_id": 0})
    new["guestNo"] = 9_999_999  # new unique key

    checks = [
        # account, what it tries, expected, action
        ("appUser", "search bookings (find)", "allowed",
         lambda: list(app[COLL].find({"city": "London"}).limit(5))),
        ("appUser", "revenue report (aggregate)", "allowed",
         lambda: list(app[COLL].aggregate([{"$group": {"_id": "$city", "r": {"$sum": "$totalPrice"}}}]))),
        ("appUser", "add a booking (W1)", "allowed", lambda: app[COLL].insert_one(dict(new))),
        ("appUser", "cancel / check out (W2, W3)", "allowed",
         lambda: app[COLL].update_one({"guestNo": 9_999_999}, {"$set": {"status": "cancelled"}})),
        ("appUser", "create an index", "denied", lambda: app[COLL].create_index("city")),
        ("appUser", "drop the unique index", "denied",
         lambda: app[COLL].drop_index("uniq_hotel_guest_dateFrom")),
        ("appUser", "delete a booking", "denied", lambda: app[COLL].delete_one({"guestNo": 9_999_999})),
        ("appUser", "switch off the validator", "denied",
         lambda: app.command("collMod", COLL, validationLevel="off")),
        ("appUser", "drop the collection", "denied", lambda: app.command("drop", COLL)),
        ("appUser", "read the profiler", "denied", lambda: list(app["system.profile"].find().limit(1))),

        ("advisorAdmin", "turn the profiler on", "allowed", lambda: adv.command("profile", 2)),
        ("advisorAdmin", "explain a query", "allowed",
         lambda: adv.command("explain", {"find": COLL, "filter": {"city": "London"}},
                             verbosity="executionStats")),
        ("advisorAdmin", "read the profiler", "allowed",
         lambda: list(adv["system.profile"].find().limit(1))),
        ("advisorAdmin", "read index sizes", "allowed", lambda: adv.command("collStats", COLL)),
        ("advisorAdmin", "read index usage", "allowed",
         lambda: list(adv[COLL].aggregate([{"$indexStats": {}}]))),
        ("advisorAdmin", "create an index", "allowed",
         lambda: adv[COLL].create_index("city", name="trial")),
        ("advisorAdmin", "drop an index", "allowed", lambda: adv[COLL].drop_index("trial")),
        ("advisorAdmin", "build an index on a sample copy", "allowed",
         lambda: (sample["s"].insert_many(list(adv[COLL].aggregate([{"$sample": {"size": 100}}]))),
                  sample["s"].create_index("city"), sample.command("collStats", "s"),
                  sample["s"].drop())),
        ("advisorAdmin", "turn the profiler off", "allowed", lambda: adv.command("profile", 0)),
        ("advisorAdmin", "add a booking", "denied", lambda: adv[COLL].insert_one(dict(new, guestNo=9_999_998))),
        ("advisorAdmin", "change a booking", "denied",
         lambda: adv[COLL].update_one({}, {"$set": {"price": 1}})),
        ("advisorAdmin", "delete a booking", "denied", lambda: adv[COLL].delete_one({})),
        ("advisorAdmin", "switch off the validator", "denied",
         lambda: adv.command("collMod", COLL, validationLevel="off")),
        ("advisorAdmin", "drop the collection", "denied", lambda: adv.command("drop", COLL)),

        # Evidence for why a custom role is needed.
        ("built-in readWrite", "create an index", "allowed", lambda: rw[COLL].create_index("city")),
    ]

    failed = 0
    for account, what, expected, action in checks:
        got = attempt(action)
        ok = got == expected
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {account:<19} {what:<34} {got}")
    print(f"\n{len(checks) - failed} of {len(checks)} checks passed")
    return failed


def main():
    ap = argparse.ArgumentParser(description="Test the two accounts on a temporary MongoDB.")
    ap.add_argument("--mongod", default="mongod")
    ap.add_argument("--port", type=int, default=27099)
    args = ap.parse_args()

    # Throwaway random passwords, used only by this temporary server.
    pw = {u: secrets.token_urlsafe(16) for u in ("root", "appUser", "advisorAdmin", "builtinUser")}

    def connect(user, password):
        return MongoClient("127.0.0.1", args.port, username=user, password=password,
                           authSource="admin", serverSelectionTimeoutMS=20_000)

    with tempfile.TemporaryDirectory(prefix="waci_roles_", ignore_cleanup_errors=True) as folder:
        server = subprocess.Popen(
            [args.mongod, "--auth", "--port", str(args.port), "--bind_ip", "127.0.0.1",
             "--dbpath", folder], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            first = MongoClient("127.0.0.1", args.port, serverSelectionTimeoutMS=20_000)
            first["admin"].command("ping")
            if server.poll() is not None:
                raise SystemExit(f"Port {args.port} is already in use. Try another --port.")
            first["admin"].command("createUser", "root", pwd=pw["root"], roles=["root"])

            root = connect("root", pw["root"])
            create_roles_and_users(root, pw)
            root["admin"].command("createUser", "builtinUser", pwd=pw["builtinUser"],
                                  roles=[{"role": "readWrite", "db": DB}])
            bookings, _ = generate(2_000, DEFAULT_SEED, date.fromisoformat(DEFAULT_TODAY))
            uri = f"mongodb://root:{pw['root']}@127.0.0.1:{args.port}/?authSource=admin"
            load_into_mongo(bookings, uri, DB, COLL, drop=False)

            failed = run_checks(connect, pw)
        finally:
            server.terminate()
            server.wait(timeout=30)
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
