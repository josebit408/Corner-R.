"""Checks for paired pilot replay."""
import unittest
import tempfile
from pathlib import Path

from cornerrepair import recovery


class RecoveryTests(unittest.TestCase):
    def test_decisions_and_shared_work(self):
        a = recovery.verify()
        self.assertEqual(a["unique_jobs"], 2784)
        self.assertEqual(a["shared"], 1012)
        self.assertEqual(a["raw_traces_remeasured"], 0)
        for r in a["outcomes"].values():
            self.assertEqual((r["initial_pass"], r["initial_fail"], r["recovered"]), (2, 2, 2))
            self.assertEqual(r["logical_calls"], 1898)

    def test_missing_original_stops_raw_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(FileNotFoundError):
                recovery.verify(Path(temp))

