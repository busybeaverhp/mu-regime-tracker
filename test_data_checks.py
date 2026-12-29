"""Offline tests of the live input gate."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import mu_pivot_indicator_backtest as tracker


def prices(day="2026-12-24"):
    return pd.DataFrame(dict(Open=[10.], High=[12.], Low=[9.], Close=[11.], Volume=[42]),
                        index=pd.to_datetime([day]))


class DataChecks(unittest.TestCase):
    def test_bad_feeds_stop_before_writing(self):
        for symbol, change, reason in [
            ("HYG", None, "missing"),
            ("WDC", prices("2026-12-23"), "date"),
            ("MU", prices().assign(Low=0), "positive"),
            ("IEF", prices().assign(High=8), "range"),
            ("SOXX", prices().assign(Close=float("nan")), "finite"),
            ("NVDA", prices().assign(Open=float("inf")), "finite"),
            ("HYG", prices().assign(Open=15), "range"),
            ("MU", prices(), "stale"),
            ("MU", prices("2026-12-30"), "future"),
        ]:
            def fetch(ticker, *args):
                if ticker == symbol:
                    if change is None:
                        raise RuntimeError("missing")
                    return change
                return prices()

            github = reason in ("stale", "future")
            with self.subTest(symbol=symbol, reason=reason), tempfile.TemporaryDirectory() as folder:
                sentinel = Path(folder) / "governor_state.json"
                sentinel.write_bytes(b"{}")
                with (
                    patch.dict(os.environ, {"GITHUB_ACTIONS": str(github).lower()}, clear=True),
                    patch("sys.argv", ["test", "--out-dir", folder]),
                    patch.object(tracker, "fetch_tiingo_daily", side_effect=fetch) as download,
                    patch.object(tracker, "datetime") as clock,
                    patch.object(tracker.time, "sleep"),
                    patch.object(tracker, "build_feature_matrix", side_effect=AssertionError("gate bypassed")),
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as error,
                ):
                    args = tracker.parse_args()
                    args.tiingo_key = True
                    clock.now.return_value = pd.Timestamp("2026-12-29 04:16Z")
                    with patch.object(tracker, "parse_args", return_value=args):
                        self.assertEqual(tracker.main(), 1)
                    self.assertIn(symbol, error.getvalue())
                    self.assertIn(reason, error.getvalue())
                    if change is None:
                        self.assertEqual(sum(c.args[0] == symbol for c in download.call_args_list), 4)
                self.assertEqual(list(Path(folder).iterdir()), [sentinel])
                self.assertEqual(sentinel.read_bytes(), b"{}")

    def test_session_deadlines(self):
        for now, expected in [
            ("2026-12-29 04:16", "2026-12-28"),
            ("2026-12-23 21:30", "2026-12-22"),
            ("2026-12-23 22:00", "2026-12-23"),
            ("2026-11-27 19:05", "2026-11-27"),
            ("2026-12-24 18:59", "2026-12-23"),
            ("2026-12-24 19:00", "2026-12-24"),
            ("2026-12-25 23:00", "2026-12-24"),
            ("2026-12-27 16:00", "2026-12-24"),
            ("2028-07-03 18:00", "2028-07-03"),
            ("2026-07-06 21:00", "2026-07-06"),
        ]:
            with self.subTest(now=now):
                self.assertEqual(str(tracker.required_session(pd.Timestamp(now, tz="UTC"))), expected)

    def test_github_date_gate(self):
        with (
            patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}, clear=True),
            patch("sys.argv", ["test"]),
            patch.object(tracker, "datetime") as clock,
            patch.object(tracker, "fetch_tiingo_daily") as fetch,
            redirect_stdout(io.StringIO()),
        ):
            args = tracker.parse_args()
            for now, day in [
                ("2026-12-29 04:16", "2026-12-28"),
                ("2026-12-23 21:30", "2026-12-22"),
                ("2026-12-25 23:00", "2026-12-24"),
                ("2026-12-27 16:00", "2026-12-24"),
            ]:
                clock.now.return_value = pd.Timestamp(now, tz="UTC")
                fetch.return_value = prices(day)
                self.assertEqual(len(tracker.live_prices(args)), 6)
            clock.now.return_value = pd.Timestamp("2026-11-27 19:05Z")
            fetch.return_value = prices("2026-11-25")
            with self.assertRaisesRegex(ValueError, "MU: stale"):
                tracker.live_prices(args)
            del os.environ["GITHUB_ACTIONS"]
            self.assertEqual(len(tracker.live_prices(args)), 6)
            args.peers = "SOXX,WDC,NVDA,IEF"
            with self.assertRaisesRegex(ValueError, "HYG"):
                tracker.live_prices(args)

    def test_retry(self):
        with patch.object(tracker, "fetch_tiingo_daily", side_effect=[RuntimeError("timeout"), prices()]), \
                patch.object(tracker.time, "sleep"), redirect_stderr(io.StringIO()):
            pd.testing.assert_frame_equal(tracker.download_prices("MU", "", "2010-01-01", None), prices())
