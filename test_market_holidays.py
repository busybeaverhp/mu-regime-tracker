"""Offline regression checks for both US equity price inputs."""
import io
import json
import unittest
from unittest.mock import patch

import pandas as pd

import mu_pivot_indicator_backtest as tracker


class MarketDaysTest(unittest.TestCase):
    def test_session_dates(self):
        keep = ["2021-06-18", "2021-12-31", "2026-11-27", "2026-12-24"]
        drop = ["2012-10-29", "2012-10-30", "2018-12-05", "2022-06-20",
                "2025-01-09", "2026-04-03", "2026-07-03", "2026-12-25",
                "2026-12-26", "2027-01-01", "2027-07-05"]
        rows = [dict(date=d, open=10, high=12, low=9, close=11, volume=42)
                for d in keep + drop]
        rows.append(dict(date="2026-12-28", open=11, high=11, low=11, close=11, volume=0))
        with patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(rows).encode())):
            prices = tracker.fetch_tiingo_daily("MU", "")
        csv = io.StringIO(pd.DataFrame(rows).to_csv(index=False))
        for frame in (prices, tracker.load_ohlcv_csv(csv)):
            with self.subTest(source=frame.index.name):
                self.assertEqual(list(frame.index.strftime("%Y-%m-%d")), keep + ["2026-12-28"])
