"""Run Steps 1–6 on an isolated authenticated MongoDB with the project roles."""

import argparse
import json
import os
import secrets
import subprocess
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from pymongo import MongoClient

from .candidates import propose
from .score import ABLATIONS, recommend
from .selectivity import SIZES, estimate, make_sample
from .storage import estimate_storage, storage_stats
from .train import train
from .workload import KEY, READ_PERCENT, gen
from create_roles import create_roles_and_users


@contextmanager
def sandbox(mongod):
    """Use a private server and throwaway credentials, never the default port."""
    host = "127.0.0.1:27650"
    passwords = {u: secrets.token_urlsafe(24) for u in ("root", "advisorAdmin", "appUser")}

    def uri(user):
        return f"mongodb://{user}:{passwords[user]}@{host}/?authSource=admin"

    with TemporaryDirectory() as folder:
        pid = Path(folder) / "server.pid"
        process = subprocess.Popen([mongod, "--auth", "--bind_ip", "127.0.0.1",
                                    "--port", "27650", "--dbpath", folder,
                                    "--pidfilepath", str(pid)], stdout=subprocess.DEVNULL)
        try:
            with MongoClient(host, serverSelectionTimeoutMS=15000) as first:
                first.admin.command("ping")
                if process.poll() is not None or int(pid.read_text()) != process.pid:
                    raise RuntimeError("Could not confirm the temporary server")
                first.admin.command("createUser", "root", pwd=passwords["root"], roles=["root"])
            with MongoClient(uri("root")) as setup:
                create_roles_and_users(setup, passwords)
                setup.hotelbench.create_collection("system.profile", capped=True, size=32 * 1024 * 1024)
            with MongoClient(uri("advisorAdmin")) as advisor:
                yield advisor.hotelbench, uri("appUser"), uri("root")
        finally:
            process.terminate()
            process.wait(timeout=30)


def check_target(source, size):
    db = source.database
    users = db.client.admin.command("connectionStatus")["authInfo"]["authenticatedUsers"]
    if {"user": "advisorAdmin", "db": "admin"} not in users:
        raise RuntimeError("Index creation requires advisorAdmin")
    if db.command("profile", -1)["was"] != 0:
        raise RuntimeError("Profiling must be off")
    if db.name != "hotelbench" or source.name not in SIZES or source.count_documents({}) != size:
        raise ValueError("Expected fresh hotelbench bookings")
    indexes = source.index_information()
    unique = indexes.get("uniq_hotel_guest_dateFrom", {})
    if (set(indexes) != {"_id_", "uniq_hotel_guest_dateFrom"} or not unique.get("unique")
            or unique.get("key") != [(field, 1) for field in KEY]):
        raise ValueError("Expected only the two permanent indexes")
    return indexes


def apply_indexes(source, result):
    """Time only the selected creates. Undo this invocation's builds on failure."""
    if source.name != result["collection"]:
        raise ValueError("Wrong collection for recommendation")
    fixed = check_target(source, result["documents"])
    if storage_stats(source)["size"] != result["data_bytes"]:
        raise ValueError("Target document bytes differ from the measured dataset")
    built = {}
    prefix = "waci_" + uuid4().hex[:12] + "_"
    try:
        for number, fields in enumerate(result["index_set"]["indexes"], 1):
            name = prefix + str(number)
            start = perf_counter()
            source.create_index(list(fields), name=name)
            built[name] = perf_counter() - start
        after = source.index_information()
        if set(after) != set(fixed) | set(built) or any(after[k] != v for k, v in fixed.items()):
            raise RuntimeError("Unexpected index changes during application")
        for name, requested in zip(built, result["index_set"]["indexes"]):
            if after[name]["key"] != list(map(tuple, requested)):
                raise RuntimeError(f"Built keys differ from recommendation for {name}")
        sizes = storage_stats(source)["indexSizes"]
        measured = {name: sizes[name] for name in built}
        if any(value <= 0 for value in measured.values()):
            raise RuntimeError("Missing index storage measurement")
        actual = sum(measured.values())
        limit = result["budget_bytes"]
        if limit is not None and actual > limit:
            raise RuntimeError(f"Actual {actual} bytes exceed budget {limit}. Rolling back.")
        return {"account": "advisorAdmin", "build_seconds": sum(built.values()),
                "seconds_by_index": built, "bytes_by_index": measured,
                "actual_bytes": actual, "budget_bytes": limit}
    except BaseException:
        for name in built:
            source.drop_index(name)
        raise


def run(server, size, mix, output, ablation=None, apply_existing=False):
    name = "bookings_" + size
    documents = SIZES[name]
    if apply_existing and not os.environ.get("ADVISOR_URI"):
        raise ValueError("Set ADVISOR_URI to use --apply-existing")
    output.mkdir(parents=True, exist_ok=False)
    with sandbox(server) as (db, app_uri, setup_uri):
        # Generation and restoring the private training copy are setup, outside Steps 1–5.
        rows, _ = gen.generate(documents, gen.DEFAULT_SEED, date.fromisoformat(gen.DEFAULT_TODAY))
        gen.load_into_mongo(rows, setup_uri, db.name, name, False)
        source = db[name]
        check_target(source, documents)
        print("Profiling 4,000 training operations", flush=True)
        start = perf_counter()
        training = train(db, app_uri, size, mix, 2103, 2102)
        profile_seconds = perf_counter() - start

        reload_start = perf_counter()
        gen.load_into_mongo(rows, setup_uri, db.name, name, True)
        del rows
        reload_seconds = perf_counter() - reload_start
        print("Generating, sampling and scoring candidates", flush=True)
        start = perf_counter()
        proposal = propose(source, training, no_esr=ablation == "no-esr")
        with make_sample(source) as sample:
            selectivity = estimate(source, sample, training, proposal)
            storage = estimate_storage(source, sample, proposal)
        result = recommend(training, selectivity, storage, ablation=ablation)
        analysis_seconds = perf_counter() - start

        if apply_existing:
            with MongoClient(os.environ["ADVISOR_URI"]) as client:
                build = apply_indexes(client.hotelbench[name], result)
        else:
            build = apply_indexes(source, result)
        spec = dict(result["index_set"], advisor_seconds=profile_seconds + analysis_seconds,
                    training_seed=2103, size=size, mix=mix)
        report = {"target": "existing" if apply_existing else "temporary",
                  "mongodb": db.client.server_info()["version"],
                  "profile_seconds": profile_seconds, "steps_2_to_5_seconds": analysis_seconds,
                  "reload_seconds_excluded": reload_seconds, "advisor_seconds": spec["advisor_seconds"],
                  "build": build, "training": training, "proposal": proposal,
                  "selectivity": selectivity, "storage": storage, "selection": result}
        for filename, data in [("report.json", report), (f"{size}-{mix}-{spec['name']}.json", spec)]:
            (output / filename).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        print("Advisor seconds", spec["advisor_seconds"], "Build seconds", build["build_seconds"])
        print("Extra index bytes", build["actual_bytes"], "Budget", build["budget_bytes"])
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mongod", help="Path to the MongoDB server executable")
    parser.add_argument("--size", choices=["100k", "500k", "1000k"], default="100k")
    parser.add_argument("--mix", choices=READ_PERCENT, default="read-heavy")
    parser.add_argument("--output", type=Path, required=True, help="New directory for report and index set")
    parser.add_argument("--ablation", choices=ABLATIONS)
    parser.add_argument("--apply-existing", action="store_true",
                        help="Leave selected indexes on the fresh collection at ADVISOR_URI")
    args = parser.parse_args()
    run(args.mongod, args.size, args.mix, args.output, args.ablation, args.apply_existing)
