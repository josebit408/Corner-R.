"""Regression checks. Modified measurements below are synthetic test inputs."""
import copy
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cornerrepair import ac_metrics, decks, grid, replay, study
from cornerrepair.common import ROOT
from tools.plot_grid import render


def fixture(table):
    def fetch(top, point, kind, index, profile, dc):
        key = decks.job(top, point, kind, index, profile)
        return copy.deepcopy(table[key]["value"])
    return fetch


class GridTests(unittest.TestCase):
    def setUp(self):
        self.fetch = fixture(replay.records())

    def test_full_replay(self):
        results, new, meta = replay.replay()
        self.assertEqual(len(new), 836)
        self.assertEqual(sum(x["trace_checked"] for x in new), 46)
        for top, expected in (("single", 10.148), ("miller", 14.091)):
            self.assertEqual(grid.verdict(results[top]), "PASS")
            worst = min(results[top], key=lambda row: row["min_UGF_MHz"])
            self.assertEqual(worst["point"], study.H)
            self.assertAlmostEqual(worst["min_UGF_MHz"], expected, places=3)
        self.assertEqual(sum(r["min_UGF_MHz"] < 10.5 for r in results["single"]), 6)
        self.assertGreaterEqual(meta["session_seconds"], meta["new_solver_seconds"])

    def test_duplicate_or_missing_point_cannot_pass(self):
        rows = [grid.decision("miller", q, self.fetch) for q in decks.POINTS]
        self.assertEqual(grid.verdict(rows[:-1]), "INCOMPLETE")
        self.assertEqual(grid.verdict(rows[1:] + rows[-1:]), "INCOMPLETE")

    def test_confirmed_witness_and_profile_conflict(self):
        for conflict, expected in ((False, "FAIL"), (True, "UNVERIFIED")):
            def changed(top, q, kind, i, p, dc):
                v = self.fetch(top, q, kind, i, p, dc)
                if kind == "AC" and (p == "standard" or not conflict):
                    v["ac"]["ugf_hz"] = 9.9e6
                    v["violations"] = ["ugf_hz"]
                return v

            row = grid.decision("single", study.H, changed)
            self.assertEqual((row["status"], row["count"], row["stop"]), (expected, 6, "AC0"))

    def test_nonfinite_ac_data_excluded(self):
        with self.assertRaises(ValueError):
            ac_metrics.parse_response("1 2 0 1 0\n2 nan 0 1 0\n4 0.3 0 1 0")

    def test_chart_matches_table(self):
        self.assertEqual(render(), (ROOT / "docs" / "hot-grid.svg").read_text(encoding="utf-8"))

    def test_all_control_decks(self):
        library = "models/sky130.lib.spice"
        for top in decks.TOPS:
            for q in decks.POINTS:
                for k, i, p in decks.SUITES:
                    text = decks.generate(top, q, k, i, p, library)
                    self.assertIn(f'.lib "{library}" {q[0]}\n', text)
                    self.assertIn(f".temp {q[2]}\n", text)
                    self.assertIn(f"VDD vdd 0 {q[1]}\n", text)
                    self.assertIn("Xbias vdd 0 sink vcas bias_network", text)
                    self.assertEqual("wrdata step.dat" in text, k == "STEP")
                    self.assertEqual("wrdata response.dat" in text, k == "AC")
                    self.assertNotIn("@TITLE@", text)


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.fetch = fixture(replay.records())

    def control(self, case, x, q, k, i, p, dc, method, phase):
        return self.fetch(case[1], q, k, i, p, dc)

    def competing(self, case, x, q, k, i, p, dc, method, phase):
        v = self.control(case, x, q, k, i, p, dc, method, phase)
        if k == "AC" and q == study.H:
            dx = (x[0] - case[2][0]) * (1 if case[1] == "single" else -1)
            v["ac"]["ugf_hz"] = 9.82e6 + dx * .6e6
            v["violations"] = ["ugf_hz"] if dx < 1 else []
        if k == "AC" and q == (study.L if case[1] == "single" else study.T):
            dy = case[2][1] - x[1]
            v["ac"]["pm_deg"] = 58 + 5 * dy
            v["violations"] = ["pm_deg"] if dy < 1 else []
        return v

    def test_unit_pairing(self):
        for _, t, x in study.STARTS:
            text = decks.generate(t, study.H, "AC", 0, "standard", "sky130.lib.spice")
            y = study.render(text, t, x)
            self.assertEqual(y.count("\nX1u"), x[0] - 1)
            self.assertEqual(y.count("\nX2u"), x[0] - 1)
            if t == "single":
                self.assertEqual(y.count("\nX7u"), x[1] - 1)
                self.assertIn("X4 ncas nleft vss vss sky130_fd_pr__nfet_01v8 W=20.38894", y)
            else:
                self.assertEqual(y.count("\nCcu"), x[1])
                self.assertIn("Rz stage1 ncomp 3130", y)
            with self.assertRaises(ValueError):
                study.render(text, t, (1, 1))

    def test_competing_violations(self):
        for case in (study.STARTS[0], study.STARTS[3]):
            a = study.Arm(case, "maximin", self.competing).run()
            b = study.Arm(case, "coordinate", self.competing).run()
            self.assertTrue(a["recovered"] and b["recovered"])
            self.assertEqual((len(a["path"]), len(b["path"])), (2, 3))
            self.assertEqual(a["code"], b["code"])
            self.assertEqual(a["path"][-1]["all_pass"], 45)

    def test_no_false_recovery_for_passing_design(self):
        a = study.Arm(study.STARTS[0], "maximin", self.control).run()
        self.assertEqual((a["calls"], a["recovered"]), (450, False))
        self.assertIsNone(study.outcomes([a])["maximin"]["recovery"])

    def test_exhausted_budget_stays_in_denominator(self):
        with patch.dict(study.CFG, {"max_calls_per_arm": 12}):
            a = study.Arm(study.STARTS[0], "maximin", self.competing).run()
        self.assertEqual(a["final"], "UNVERIFIED")
        self.assertEqual(study.outcomes([a])["maximin"]["recovery"], 0)

    def test_step_only(self):
        def step_failure(*args):
            value = self.control(*args)
            if args[3] == "STEP":
                value["edges"]["rise"]["status"] = "FAIL"
                value["status"] = "FAIL"
            return value

        row = study.Arm(study.STARTS[1], "coordinate", step_failure).run()
        self.assertEqual((row["initial"], row["calls"], row["recovered"]), ("FAIL", 362, False))

    @unittest.skipUnless(os.name == "posix", "Optional simulator uses POSIX file locking")
    def test_resume_and_reject_changed_file(self):
        from cornerrepair import simulate
        case = study.STARTS[0]
        seen = []

        def fake(command, cwd, stdout, **kwargs):
            v = self.fetch("single", study.H, "DC", 0, "standard", {})
            stdout.write(("".join(f"cr_{k} = {x}\n" for k, x in v.items())
                          + "ngspice-45.2 done\n").encode())
            seen.append(cwd)
            (work / "PAUSE").touch()
            from types import SimpleNamespace
            return SimpleNamespace(returncode=0)

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            identity = dict(library="mock", binary="mock", case=case[0])
            with (work / ".lock").open("a") as lock:
                def ledger():
                    return simulate.Ledger(work, identity, lock, 1, fake)

                a = ledger()
                with contextlib.redirect_stdout(io.StringIO()):
                    a.run()
                self.assertEqual(a.phase, "PAUSED")
                (work / "PAUSE").unlink()
                args = (case, case[2], study.H, "DC", 0, "standard", {}, "coordinate", "grid0")
                ledger().fetch(*args)
                self.assertEqual(len(seen), 1)
                (seen[0] / "solver.log").write_text("corrupt")
                with self.assertRaisesRegex(ValueError, "changed file"):
                    ledger().fetch(*args)


if __name__ == "__main__":
    unittest.main()
