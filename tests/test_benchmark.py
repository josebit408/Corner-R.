"""End-to-end replay, negative controls and checks on the released figure."""
import copy
import unittest
from unittest.mock import patch

from cornerrepair import benchmark as bench, ordering, radius, study, verify
from cornerrepair.common import ROOT
from cornerrepair.ranker import Ranker
from tools.plot_repair import render


class OrderingTests(unittest.TestCase):
    def test_confirmed_stream(self):
        calls, seconds = ordering.confirm()
        self.assertEqual(calls, {65: (1264, 1176), 60: (1508, 1504)})
        self.assertAlmostEqual(1 - seconds[1] / seconds[0], 0.0683144, places=6)

    def test_unseen_corners_receive_no_feedback(self):
        bounds = ordering.BOUNDS["miller"]
        widths = {key: (lo + hi) / 2 for key, (lo, hi) in bounds.items()}
        ranker = Ranker(bounds, ordering.UNIT, ordering.HISTORY, [])
        plan = ranker.begin("x", widths)
        old = copy.deepcopy(ranker.models)
        first = plan["order"][0]
        ranker.finish("x", [(first, "FAIL")])
        for corner in plan["order"][1:]:
            self.assertEqual(vars(old[corner]), vars(ranker.models[corner]))
        self.assertGreater(ranker.begin("y", widths)["probability"][first], 0.5)

    def test_costs_and_incomplete_prefix(self):
        bounds = ordering.BOUNDS["miller"]
        widths = {key: (lo + hi) / 2 for key, (lo, hi) in bounds.items()}
        ranker = Ranker(bounds, dict(ordering.UNIT, H=4), ordering.HISTORY, [])
        self.assertEqual(ranker.begin("x", widths)["order"][-1], "H")
        with self.assertRaises(ValueError):
            ranker.finish("x", [("T", "PASS")])
        ranker.abort()

    def test_paired_draws(self):
        seconds, calls = ordering.paired_timing()
        self.assertEqual(calls, (160, 136))
        self.assertAlmostEqual(seconds[0] - seconds[1], 191.937, places=3)


class RepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = bench.records(bench.REPAIR / "h1.jsonl")
        cls.history.update(bench.records(bench.REPAIR / "extension.jsonl"))

    def test_replay(self):
        self.assertEqual(verify.check_data(), 33)
        original, followup, screen = bench.verify()
        self.assertEqual([(r, f) for _, r, f, _ in original], [(2, 4)] * 4)
        self.assertEqual([x["recovered"] for x in followup], [2, 3, 4, 4, 4])
        self.assertEqual([x["logical_calls"] for x in followup], [2116, 2588, 3038, 2974, 2952])
        self.assertEqual(followup[-1]["distinct_repairs"], 3)
        self.assertEqual(screen["A01L"], "PENDING_GRID")
        self.assertEqual(list(screen.values()).count("FAIL"), 5)
        self.assertNotIn("PASS", screen.values())

    def test_missing_last_step_is_an_error(self):
        incomplete = self.history.copy()
        del incomplete[bench.physical(2000, (16, 7), study.schedule("single")[-1], "STEP", 0, "refined")]
        with self.assertRaisesRegex(ValueError, "Missing measurement"):
            radius.decide(("blind", "single", (19, 7)), "adaptive", bench.Lookup(incomplete, 2000))

    def test_identifier_does_not_influence_radius(self):
        for start, jump, n in [((20, 10), 4, 506), ((19, 7), 3, 534)]:
            r = radius.decide(("blind", "single", start), "adaptive", bench.Lookup(self.history, 2000))
            self.assertEqual((r["jump"], r["logical_calls"]), (jump, n))
            self.assertEqual(r["attempts"][-1]["passed_points"], 45)

    def test_mispredicted_jump_recovers_locally_then_extends(self):
        with patch.object(radius, "priority", return_value=3):
            r = radius.decide(("blind", "single", (20, 10)), "adaptive", bench.Lookup(self.history, 2000))
        self.assertEqual([x["phase"] for x in r["attempts"]],
                         ["grid0", "jump3", "grid1", "grid2", "extension4"])
        self.assertTrue(r["recovered"])

    def test_one_job_short_is_unverified(self):
        with patch.dict(study.CFG, max_calls_per_arm=505), patch.object(radius, "LIMIT", 505):
            r = radius.decide(("blind", "single", (20, 10)), "adaptive", bench.Lookup(self.history, 2000))
        self.assertEqual((r["initial"], r["final"], r["recovered"]), ("FAIL", "UNVERIFIED", False))

    def test_start_load_and_templates(self):
        for load, x in bench.ALL_STARTS.values():
            deck = bench.make_deck(load, x, study.H, "AC", 0, "standard", "models/sky130.lib.spice")
            self.assertIn(f"\nCL out 0 {load / 1000:g}p\n", deck)
            self.assertIn("sky130_fd_pr__res_xhigh_po", deck)
            self.assertIn("sky130_fd_pr__res_high_po_1p41", deck)

    def test_figure_matches_decisions(self):
        self.assertEqual(render(), (ROOT / "docs/repair.svg").read_text(encoding="utf-8"))
