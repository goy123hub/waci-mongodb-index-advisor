import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from .advisor import apply_indexes
from .experiments import check_spec, index_path


class AdvisorTests(unittest.TestCase):
    def setUp(self):
        self.source = Mock()
        self.source.name = "bookings_100k"
        self.source.database.name = "hotelbench"
        self.source.database.client.admin.command.return_value = {
            "authInfo": {"authenticatedUsers": [{"user": "advisorAdmin", "db": "admin"}]}}
        self.source.database.command.return_value = {"was": 0}
        self.source.count_documents.return_value = 100000
        self.fixed = {"_id_": {"key": [("_id", 1)]}, "uniq_hotel_guest_dateFrom": {
            "key": [("hotelNo", 1), ("guestNo", 1), ("dateFrom", 1)], "unique": True}}
        self.indexes = dict(self.fixed)
        self.source.index_information.side_effect = lambda: self.indexes.copy()
        self.source.create_index.side_effect = self.create
        self.source.drop_index.side_effect = self.indexes.pop
        self.result = {"collection": "bookings_100k", "documents": 100000, "data_bytes": 5000,
                       "budget_bytes": 1000, "index_set": {"indexes": [[["city", 1]], [["stars", 1]]]}}
        stats = patch("waci.advisor.storage_stats", side_effect=self.stats)
        stats.start()
        self.addCleanup(stats.stop)

    def stats(self, source):
        return {"size": 5000, "indexSizes": {key: 500 for key in self.indexes}}

    def create(self, fields, name):
        self.indexes[name] = {"key": list(map(tuple, fields))}

    def test_fixed_excluded_exact_fit(self):
        result = apply_indexes(self.source, self.result)
        self.assertEqual(result["actual_bytes"], 1000)
        self.assertEqual(len(result["seconds_by_index"]), 2)
        self.assertEqual(len(self.indexes), 4)

    def test_rollback_on_overrun(self):
        self.result["budget_bytes"] = 999
        with self.assertRaisesRegex(RuntimeError, "exceed budget"):
            apply_indexes(self.source, self.result)
        self.assertEqual(self.indexes, self.fixed)

    def test_rollback_after_partial_failure(self):
        def fail_second(fields, name):
            if len(self.indexes) > 2:
                raise RuntimeError("build failed")
            self.create(fields, name)
        self.source.create_index.side_effect = fail_second
        with self.assertRaisesRegex(RuntimeError, "build failed"):
            apply_indexes(self.source, self.result)
        self.assertEqual(self.indexes, self.fixed)

    def test_refuse_unknown_index(self):
        self.indexes["other"] = {"key": [("price", -1)]}
        with self.assertRaises(ValueError):
            apply_indexes(self.source, self.result)
        self.source.create_index.assert_not_called()
        self.source.drop_index.assert_not_called()

    def test_require_advisor(self):
        self.source.database.client.admin.command.return_value = {"authInfo": {"authenticatedUsers": []}}
        with self.assertRaisesRegex(RuntimeError, "advisorAdmin"):
            apply_indexes(self.source, self.result)
        self.source.create_index.assert_not_called()

    def test_size_specific_mindexer(self):
        for size in ("100k", "500k", "1000k"):
            path = index_path(size, "mixed", "mindexer")
            spec = json.loads(path.read_text())
            check_spec(spec, size, "mixed", "mindexer")
            with self.assertRaises(ValueError):
                check_spec(spec, "wrong-size", "mixed", "mindexer")

    def test_reject_wrong_key_direction(self):
        def wrong(fields, name):
            self.indexes[name] = {"key": [(fields[0][0], -1)]}
        self.source.create_index.side_effect = wrong
        with self.assertRaisesRegex(RuntimeError, "Built keys differ"):
            apply_indexes(self.source, self.result)
        self.assertEqual(self.indexes, self.fixed)

    def test_saved_advisor_reports(self):
        for mix in ("read-heavy", "mixed", "write-heavy"):
            folder = Path(f"results/advisor/100k-{mix}")
            report = json.loads((folder / "report.json").read_text())
            spec = json.loads((folder / f"100k-{mix}-WACI.json").read_text())
            scored = json.loads(Path(f"results/scoring/100k-{mix}-2103.json").read_text())
            self.assertEqual(report["selection"], scored)
            self.assertEqual(spec["indexes"], scored["index_set"]["indexes"])
            self.assertAlmostEqual(spec["advisor_seconds"], report["profile_seconds"]
                                   + report["steps_2_to_5_seconds"])
            build = report["build"]
            self.assertEqual(build["account"], "advisorAdmin")
            self.assertAlmostEqual(build["build_seconds"], sum(build["seconds_by_index"].values()))
            self.assertEqual(len(build["bytes_by_index"]), len(spec["indexes"]))
            self.assertEqual(build["actual_bytes"], sum(build["bytes_by_index"].values()))
            self.assertLessEqual(build["actual_bytes"], build["budget_bytes"])
