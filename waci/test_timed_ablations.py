import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from .check_ablations import audit
from .check_runs import check_pass, summarize
from .experiments import matrix
from .timed_ablations import jobs, SCOPE


class TimedAblationTests(unittest.TestCase):
    def test_exact_matrix_and_separate_controls(self):
        tasks = jobs()
        self.assertEqual(len(tasks), 45)
        self.assertEqual(len({filename for job, path, filename in tasks}), 45)
        self.assertEqual({job for job, path, filename in tasks if job[3] != "WACI"},
                         set(matrix(True)))
        self.assertEqual({job for job, path, filename in tasks if job[3] == "WACI"},
                         {job for job in matrix() if job[0] == "100k" and job[3] == "WACI"})

    def test_sample_sd_over_repeats(self):
        self.assertEqual(summarize([{"x": 1}, {"x": 2}, {"x": 3}]),
                         {"x": {"mean": 2, "sample_sd": 1}})

    def test_reject_incomplete_folder(self):
        with TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                audit(Path(folder))

    def test_reject_corrupt_statistics(self):
        # Use a prior real record as a fixture, without changing the file on disk.
        raw = json.loads(Path("results/pilot-q1q8/100k-read-heavy-1-WACI.json").read_text())
        raw["scope"] = SCOPE
        spec = json.loads(Path(raw["index_file"]).read_text())
        job = ("100k", "read-heavy", 1, "WACI")
        check_pass(raw, job, spec, SCOPE)
        raw["metrics"]["all searches p95 (ms)"] += 1
        with self.assertRaisesRegex(ValueError, "p95"):
            check_pass(raw, job, spec, SCOPE)
