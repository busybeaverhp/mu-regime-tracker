"""Offline checks for the append-only model history."""
import csv
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import mu_pivot_indicator_backtest as tracker


class PredictionLogTest(unittest.TestCase):
    def test_local_then_github_then_revised_github(self):
        calls = {f"F{i}": ["NEUTRAL", call] for i, call in enumerate(
            ["UPTREND", "DOWNTREND", "NEUTRAL", "UPTREND", "NEUTRAL"], 1)}
        convictions = {name: [0, i / 7] for i, name in enumerate(calls)}
        prices = pd.DataFrame({"Close": [10., 11.]}, index=pd.date_range("2026-12-23", periods=2))
        peers = {"IEF": prices.copy()}
        state = dict(as_of_date="2026-12-24", close=11., champion_framework="F1")

        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True):
            path = Path(folder) / "model_prediction_log.csv"

            def run():
                tracker.append_prediction_log(path, state, calls, convictions, "MU",
                                              "tiingo", prices, peers)

            run()
            os.environ.update(GITHUB_ACTIONS="true", GITHUB_SHA="a" * 40)
            run()
            original = path.read_bytes()
            state["champion_framework"] = "F2"
            peers["IEF"].iloc[0, 0] += 0.01
            run()
            self.assertTrue(path.read_bytes().startswith(original))
            with path.open(newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 15)
            self.assertEqual(len({r["run_id"] for r in rows}), 3)
            self.assertEqual(rows[0]["price_sha256"], rows[5]["price_sha256"])
            self.assertNotEqual(rows[5]["price_sha256"], rows[10]["price_sha256"])
            for start, champion in [(0, "F1"), (5, "F1"), (10, "F2")]:
                batch = rows[start:start + 5]
                self.assertEqual({r["model"] for r in batch}, set(calls))
                for row in batch:
                    model = row["model"]
                    self.assertEqual(row["is_official"], str(start == 5))
                    self.assertEqual(row["is_champion"], str(model == champion))
                    self.assertEqual(row["call"], calls[model][-1])
                    self.assertEqual(float(row["conviction"]), convictions[model][-1])
            path.write_text("wrong header\n")
            with self.assertRaises(ValueError):
                run()
