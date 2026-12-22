import unittest
from fractions import Fraction

from .pilot import LAMBDAS, MIXES, inputs
from .score import affected_writes, greedy, recommend


class ScoreTests(unittest.TestCase):
    def test_write_overlap(self):
        report = {"writes": {"W1": 10, "W2": 4, "W3": 3}, "open_checkouts": 2}
        self.assertEqual(affected_writes([("city", 1)], report), 10)
        self.assertEqual(affected_writes([("dateTo", 1), ("totalPrice", 1)], report), 12)
        self.assertEqual(affected_writes([("status", 1), ("dateTo", 1)], report), 17)

    def test_skip_oversize_exact_fit_and_nonpositive(self):
        rows = [{"queries": [q], "score": score, "estimated_bytes": size}
                for q, score, size in [("A", 8, 6), ("B", 7, 5), ("C", 6, 4),
                                       ("D", 0, 1), ("E", -1, 1)]]
        decisions = greedy(reversed(rows), 10)
        self.assertEqual([r["decision"] for r in decisions],
                         ["selected", "over_budget", "selected", "nonpositive", "nonpositive"])
        self.assertEqual([r["decision"] for r in greedy(rows[3:], 10)],
                         ["nonpositive", "nonpositive"])

    def test_ties_choose_smaller_then_query_id(self):
        rows = [{"queries": [q], "score": 4, "estimated_bytes": size}
                for q, size in [("C", 3), ("B", 2), ("A", 2)]]
        self.assertEqual(greedy(rows, 3)[0]["queries"], ["A"])

    def test_shared_index_sums_benefits_but_charges_writes_once(self):
        train, sel, storage = inputs("read-heavy")
        # Synthetic prefix case, separate from the actual Step 2 candidates.
        first, second = storage["candidates"][:2]
        first["queries"].extend(second["queries"])
        sel["queries"]["Q2"]["keys"] = first["keys"]
        storage["candidates"].remove(second)
        storage["total_estimated_bytes"] -= second["estimated_bytes"]
        result = recommend(train, sel, storage, 5)
        row = next(r for r in result["ranked"] if len(r["queries"]) == 2)
        self.assertAlmostEqual(row["benefit"], .2 * (100000 - 74 * 10 / 760)
                               + .1 * (100000 - 52 * 10 / 380))
        self.assertEqual(row["write_penalty"], 600)

    def test_reject_mismatched_reports_and_bad_parameters(self):
        train, sel, storage = inputs("mixed")
        for penalty in [-1, float("nan"), float("inf")]:
            with self.assertRaises(ValueError):
                recommend(train, sel, storage, penalty)
        for bad in [dict(storage, data_bytes=100000000), dict(storage, sample_seed=42),
                    dict(storage, total_estimated_bytes=1)]:
            with self.assertRaises(ValueError):
                recommend(train, sel, bad)
        with self.assertRaises(ValueError):
            recommend(train, inputs("read-heavy")[1], storage)
        storage["candidates"][0]["queries"].append("Q2")
        with self.assertRaises(ValueError):
            recommend(train, sel, storage)

    def test_pilot_scores_from_raw_match_counts(self):
        # Independent exact arithmetic for the eight single-query candidates.
        for mix in MIXES:
            train, sel, storage = inputs(mix)
            for penalty in LAMBDAS:
                result = recommend(train, sel, storage, penalty)
                self.assertEqual(result["budget_bytes"], 5639744)
                for row in result["ranked"]:
                    q, = row["queries"]
                    stats = sel["queries"][q]
                    matches = stats["sample_matches_including_repeats"]
                    saved = 100000 * stats["reads"] - 10 * matches
                    benefit = Fraction(saved, train["reads"])
                    writes = train["writes"]["W1"]
                    if q in ("Q2", "Q3", "Q5", "Q6"):
                        writes = sum(train["writes"].values())
                    size = next(c["sample_bytes"] * 10 for c in storage["candidates"]
                                if c["queries"] == [q])
                    expected = (benefit - penalty * writes) * 1000000 / size
                    self.assertAlmostEqual(row["score"], float(expected), places=8)
                self.assertLessEqual(result["estimated_selected_bytes"], result["budget_bytes"])

    def test_default_and_fixed_index_comparison(self):
        for mix in MIXES:
            reports = inputs(mix)
            normal = recommend(*reports)
            fixed = recommend(*reports, baseline="fixed_indexes")
            for result in (normal, fixed):
                rows = [r for r in result["ranked"] if r["decision"] == "selected"]
                expected = {"Q7", "Q4", "Q1"}
                if result is normal and mix != "write-heavy":
                    expected.add("Q5")
                self.assertEqual({r["queries"][0] for r in rows}, expected)
                self.assertEqual(result["index_set"]["indexes"], [r["keys"] for r in rows])
                self.assertEqual(result["estimated_selected_bytes"], sum(r["estimated_bytes"] for r in rows))
