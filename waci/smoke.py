"""Isolated integration test. Run from the repo root with python -m waci.smoke PATH_TO_MONGOD."""

import json
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from pymongo import MongoClient

from .train import train


@contextmanager
def fresh_database(server, port, documents=100000):
    # Use a private data directory and stop the temporary server after the test.
    uri = f"mongodb://127.0.0.1:{port}"
    with TemporaryDirectory() as folder:
        process = subprocess.Popen([server, "--dbpath", folder, "--port", str(port),
                                    "--bind_ip", "127.0.0.1", "--nounixsocket",
                                    "--logpath", str(Path(folder) / "server.log")])
        try:
            with MongoClient(uri, serverSelectionTimeoutMS=10000) as client:
                if client.admin.command("serverStatus")["pid"] != process.pid:
                    raise RuntimeError("Port already in use")
                subprocess.run([sys.executable, "code/generate_bookings.py", "--uri", uri,
                                "--n", str(documents), "--summary", str(Path(folder) / "data.json")],
                               check=True, stdout=subprocess.DEVNULL)
                yield client.hotelbench, uri
        finally:
            process.terminate()
            process.wait()


def main(server):
    mix = sys.argv[2] if len(sys.argv) > 2 else "read-heavy"
    port = {"read-heavy": 27643, "mixed": 27644, "write-heavy": 27645}[mix]
    with fresh_database(server, port) as (db, uri):
        db.create_collection("system.profile", capped=True, size=32 * 1024 * 1024)
        result = train(db, uri, "100k", mix, 2103, 2102)
        assert db.command("profile", -1)["was"] == 0
        assert db.bookings_100k.count_documents({}) == 100000 + result["writes"]["W1"]
        result.update(test="isolated training", mongodb=db.client.server_info()["version"])
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
