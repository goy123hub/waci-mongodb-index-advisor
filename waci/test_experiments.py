import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from .batch import execute, plan, preflight
from .experiments import ABLATION_METHODS, METHODS, OPS, SEED, validate


class ExperimentTests(unittest.TestCase):
    def test_matrix(self):
        for ablations, methods, count in [(False, METHODS, 135), (True, ABLATION_METHODS, 36)]:
            jobs = plan(ablations, Path("approved"))
            self.assertEqual(len(jobs), count)
            self.assertEqual(len({filename for _, _, filename in jobs}), count)
            self.assertEqual({job[3] for job, _, _ in jobs}, set(methods))
            self.assertEqual({job[2] for job, _, _ in jobs}, {1, 2, 3})
            if ablations:
                self.assertEqual({job[0] for job, _, _ in jobs}, {"100k"})

    def test_ablations_have_matching_files(self):
        self.assertEqual(preflight(plan(True)), [])

    def test_preflight_catches_missing_or_wrong_input(self):
        with TemporaryDirectory() as folder:
            first = plan(False, Path(folder))[:1]
            self.assertTrue(preflight(first))
            path = first[0][1]
            path.write_text(json.dumps({"name": "wrong", "indexes": []}))
            self.assertTrue(preflight(first))
            path.write_text(json.dumps({"name": "WACI", "indexes": [], "training_seed": SEED}))
            self.assertTrue(preflight(first))

    def test_incomplete_or_invalid_pass(self):
        job = ("100k", "read-heavy", 1, "WACI")
        path = Path("results/pilot/100k-read-heavy-1-WACI.json")
        raw = json.loads(path.read_text())
        validate(raw, job, SEED)
        for change in [dict(profiler="on"), dict(seed=2103), dict(operations=OPS-1),
                       dict(latency_ms=[]), dict(index_bytes={}), dict(mean_latency_ms=0)]:
            with self.assertRaises(ValueError):
                validate(dict(raw, **change), job, SEED)

    @patch("waci.batch.run_job")
    def test_mismatched_plans(self, run):
        run.side_effect = [{"plan_sha256": "a"}, {"plan_sha256": "b"}]
        with TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "Workload mismatch"):
                execute("unused", plan(False)[:2], Path(folder), "main")
