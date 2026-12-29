#!/usr/bin/env python3
"""
Micron ($MU) Self-Evolving v3.0 Multi-Model Regime & Governor Engine
====================================================================
Implements the Three-Governor Self-Evolving Quantitative Architecture:
  1. Signal Governor (Outer Loop): Pulls $MU + free Tiingo cross-asset lead-lag
     feeds (SOXX, WDC, NVDA, HYG, IEF) and scores an 18-feature pool via purged
     Out-of-Sample Spearman Information Coefficient (IC), automatically muting
     decayed hindsight features and activating leading drivers.
  2. Framework Governor (Inner Loop): Runs 4 distinct competing model classes
     daily in a Champion-Challenger Arena (Chandelier ATR Trend, Cross-Asset
     Purged Ridge ML, Volatility-Regime Markov Filter, and IC/EV Meta-Ensemble),
     graded on Triple-Barrier (+2.0 ATR / -1.5 ATR) Expected Value (EV) &
     Profit Factor rather than raw calendar-day coinflips.
  3. Stability Governor (Hysteresis Gate): Enforces state-persistence entry/exit
     hysteresis and trailing 3.2x ATR Chandelier stops so macro regimes form
     contiguous solid UPTREND (green) and DOWNTREND (red) campaigns without
     noisy yellow stripes, separating tactical trim/cover badges from trend state.
  4. Executive Report Generator: Calls Google AI Studio's free-tier Gemini API
     (gemini-3.8-flash / gemini-3.6-flash / gemini-3.5-flash-lite) when
     GEMINI_API_KEY is set—with a deterministic quantitative fallback—writing
     `results/daily_governor_report.md` and `results/governor_state.json` while
     keeping `results/mu_latest_regime.json` 100% compatible with Google Tasks.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from uuid import uuid4
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from pandas.tseries.holiday import (
    AbstractHolidayCalendar, GoodFriday, Holiday, USLaborDay,
    USMartinLutherKingJr, USMemorialDay, USPresidentsDay,
    USThanksgivingDay, nearest_workday, sunday_to_monday,
)
from scipy.stats import spearmanr


# ---------------------------------------------------------------------------
# Constants & Configuration
# ---------------------------------------------------------------------------

DEFAULT_PEERS = ["SOXX", "WDC", "NVDA", "HYG", "IEF"]

TB_HORIZON_DAYS = 20
TB_UPPER_ATR = 2.0
TB_LOWER_ATR = 1.5
FLIP_PENALTY_ATR = 0.15
PURGE_EMBARGO_BARS = 21

GEMINI_FREE_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
]

POST_MORTEM_BUCKETS: List[str] = [
    "MACRO_SOXX_SHOCK",
    "EARNINGS_OR_MEMORY_NEWS",
    "PREMATURE_COUNTERTREND",
    "LOW_ADX_WHIPSAW",
    "UNTAGGED_NEEDS_REVIEW",
]


# ---------------------------------------------------------------------------
# 1. Multi-Asset Lead-Lag Data Ingestion (Tiingo Free API, CSV, or Demo)
# ---------------------------------------------------------------------------

class USEquityHolidays(AbstractHolidayCalendar):
    """Full-day closures for the tracker's 2010 onward US equity history."""
    # https://www.nyse.com/markets/hours-calendars
    rules = [
        # A Saturday New Year does not close the preceding Friday.
        Holiday("New Year", month=1, day=1, observance=sunday_to_monday),
        USMartinLutherKingJr, USPresidentsDay, GoodFriday, USMemorialDay,
        Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01",
                observance=nearest_workday),
        Holiday("Independence Day", month=7, day=4, observance=nearest_workday),
        USLaborDay, USThanksgivingDay,
        Holiday("Christmas", month=12, day=25, observance=nearest_workday),
    ]


# Add newly announced full-day closures here. Early closes are trading days.
SPECIAL_CLOSURES = pd.to_datetime([
    "2012-10-29", "2012-10-30",  # Hurricane Sandy
    "2018-12-05", "2025-01-09",  # National days of mourning
])


def trading_sessions(raw: pd.DataFrame) -> pd.DataFrame:
    days = raw.index.normalize()
    if days.hasnans:
        raise ValueError("Missing trading date")
    if raw.empty:
        raise ValueError("No dated prices")
    holidays = USEquityHolidays().holidays(days.min(), days.max())
    sessions = raw.loc[(days.day_of_week < 5) & ~days.isin(holidays.union(SPECIAL_CLOSURES))]
    if sessions.empty:
        raise ValueError("No US trading sessions in price data")
    return sessions


def fetch_tiingo_daily(
    ticker: str,
    api_key: str,
    start_date: str = "2010-01-01",
    end_date: Optional[str] = None,
) -> pd.DataFrame:
    """Fetch split- and dividend-adjusted daily OHLCV from Tiingo's free REST API."""
    params = {"startDate": start_date, "format": "json"}
    if end_date:
        params["endDate"] = end_date
    query = urllib.parse.urlencode(params)
    url = f"https://api.tiingo.com/tiingo/daily/{ticker.upper()}/prices?{query}"

    req = urllib.request.Request(
        url,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Token {api_key}",
            "User-Agent": "MU-SelfEvolving-v3/3.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Tiingo API HTTP {exc.code} for {ticker}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error contacting Tiingo API: {exc}") from exc

    if not payload:
        raise ValueError(f"Tiingo returned zero rows for {ticker} starting {start_date}.")

    raw = pd.DataFrame(payload)
    raw["date"] = pd.to_datetime(raw["date"]).dt.tz_localize(None)
    raw = raw.sort_values("date").drop_duplicates(subset=["date"]).set_index("date")

    raw = trading_sessions(raw)

    col_map = {
        "Open": "adjOpen" if "adjOpen" in raw.columns else "open",
        "High": "adjHigh" if "adjHigh" in raw.columns else "high",
        "Low": "adjLow" if "adjLow" in raw.columns else "low",
        "Close": "adjClose" if "adjClose" in raw.columns else "close",
        "Volume": "adjVolume" if "adjVolume" in raw.columns else "volume",
    }
    df = pd.DataFrame({k: pd.to_numeric(raw[v], errors="coerce") for k, v in col_map.items()})
    df.index.name = "Date"
    return df


def required_session(now: datetime) -> date:
    """Most recent US equity session closed for at least one hour."""
    local = now.astimezone(ZoneInfo("America/New_York"))
    days = pd.date_range(end=local.date(), periods=14)
    sessions = trading_sessions(pd.DataFrame({"day": days}, index=days))
    today = local.date()
    # July 3 and Christmas Eve only qualify when the exchange is open.
    after_thanksgiving = today.month == 11 and today.weekday() == 4 and 23 <= today.day <= 29
    early = after_thanksgiving or (today.month, today.day) in {(7, 3), (12, 24)}
    if sessions.index[-1].date() == today and local.hour < (14 if early else 17):
        return sessions.index[-2].date()
    return sessions.index[-1].date()


def download_prices(ticker: str, api_key: str, start: str, end: Optional[str]) -> pd.DataFrame:
    for attempt in range(4):
        try:
            frame = fetch_tiingo_daily(ticker, api_key, start, end)
            if frame is None or frame.empty:
                raise ValueError("missing prices")
            return frame
        except Exception as exc:
            if attempt == 3:
                raise ValueError(f"{ticker}: download failed after 4 attempts ({exc})") from exc
            print(f"[WARN] {ticker}: download failed, retry {attempt + 1}/3", file=sys.stderr)
            time.sleep(2 ** attempt)


def validate_prices(ticker: str, frame: pd.DataFrame) -> None:
    prices = frame[["Open", "High", "Low", "Close"]]
    low, high = prices["Low"], prices["High"]
    for invalid, reason in [
        (~np.isfinite(prices).all(axis=1), "prices must be finite"),
        ((prices <= 0).any(axis=1), "prices must be positive"),
        (~prices["Open"].between(low, high) | ~prices["Close"].between(low, high),
         "invalid high/low range"),
    ]:
        if invalid.any():
            raise ValueError(f"{ticker} {prices.index[invalid][0].date()}: {reason}")


def live_prices(args: argparse.Namespace) -> Dict[str, pd.DataFrame]:
    primary = args.ticker.upper()
    symbols = [primary, *(p.strip().upper() for p in args.peers.split(",") if p.strip())]
    if args.benchmark:
        symbols.append(args.benchmark.upper())
    missing = {"MU", *DEFAULT_PEERS}.difference(symbols)
    if missing:
        raise ValueError(f"Missing required tickers: {', '.join(sorted(missing))}")

    feeds = {}
    for symbol in dict.fromkeys(symbols):
        print(f"[INFO] Fetching ${symbol} from Tiingo...")
        frame = download_prices(symbol, args.tiingo_key, args.start, args.end)
        validate_prices(symbol, frame)
        feeds[symbol] = frame

    latest = feeds["MU"].index[-1].date()
    if os.environ.get("GITHUB_ACTIONS") == "true":
        now = datetime.now(timezone.utc)
        minimum = required_session(now)
        if latest < minimum:
            raise ValueError(f"MU: stale date {latest}, need at least {minimum}")
        if latest > now.astimezone(ZoneInfo("America/New_York")).date():
            raise ValueError(f"MU: future date {latest}")
    for symbol, frame in feeds.items():
        day = frame.index[-1].date()
        if day != latest:
            raise ValueError(f"{symbol}: latest date {day} differs from MU {latest}")
    return feeds


def load_ohlcv_csv(csv_path: str) -> pd.DataFrame:
    """Load and normalize a local OHLCV CSV file."""
    raw = pd.read_csv(csv_path)
    lower_cols = {c.strip().lower().replace("_", " "): c for c in raw.columns}

    date_col = next(
        (lower_cols[k] for k in ("date", "datetime", "timestamp", "time") if k in lower_cols),
        None,
    )
    if date_col is None:
        raise ValueError(f"Could not find a Date column in {csv_path}.")

    raw[date_col] = pd.to_datetime(raw[date_col], errors="coerce").dt.tz_localize(None)
    raw = raw.dropna(subset=[date_col]).sort_values(date_col).drop_duplicates(subset=[date_col])
    raw = trading_sessions(raw.set_index(date_col))

    def pick(*names: str, required: bool = True) -> Optional[pd.Series]:
        for name in names:
            if name in lower_cols:
                return pd.to_numeric(raw[lower_cols[name]], errors="coerce")
        if required:
            raise ValueError(f"Missing required column ({names}) in {csv_path}.")
        return None

    open_s = pick("adj open", "adjopen", "open")
    high_s = pick("adj high", "adjhigh", "high")
    low_s = pick("adj low", "adjlow", "low")
    raw_close = pick("close")
    adj_close = pick("adj close", "adjclose", "adjusted close", required=False)
    vol_s = pick("adj volume", "adjvolume", "volume", "vol", required=False)

    if adj_close is not None and "adj open" not in lower_cols and "adjopen" not in lower_cols:
        ratio = (adj_close / raw_close.replace(0, np.nan)).fillna(1.0)
        open_s = open_s * ratio
        high_s = high_s * ratio
        low_s = low_s * ratio
        close_s = adj_close
    else:
        close_s = raw_close

    if vol_s is None:
        vol_s = pd.Series(1_000_000.0, index=raw.index)

    df = pd.DataFrame(
        {"Open": open_s, "High": high_s, "Low": low_s, "Close": close_s, "Volume": vol_s.fillna(0.0)}
    )
    df.index.name = "Date"
    return df.dropna(subset=["Open", "High", "Low", "Close"]).copy()


def generate_demo_multi_asset_data(
    n_bars: int = 2500,
    seed: int = 42,
) -> Tuple[pd.DataFrame, Dict[str, pd.DataFrame]]:
    """Generate realistic multi-asset lead-lag semiconductor + credit cycle data for offline verification."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2017-01-03", periods=n_bars)
    t = np.arange(n_bars, dtype=float)

    credit_wave = 0.08 * np.sin(2 * np.pi * (t + 35.0) / 420.0)
    hyg_close = 75.0 * np.exp(0.0001 * t + credit_wave + np.cumsum(rng.normal(0, 0.004, n_bars)))
    ief_close = 100.0 * np.exp(0.00005 * t - 0.4 * credit_wave + np.cumsum(rng.normal(0, 0.0035, n_bars)))

    semi_wave = 0.30 * np.sin(2 * np.pi * (t + 14.0) / 420.0) + 0.12 * np.sin(2 * np.pi * (t + 8.0) / 145.0)
    soxx_close = 120.0 * np.exp(0.0005 * t + semi_wave + np.cumsum(rng.normal(0, 0.013, n_bars)))
    nvda_close = 40.0 * np.exp(0.0008 * t + 1.35 * semi_wave + np.cumsum(rng.normal(0, 0.019, n_bars)))
    wdc_close = 45.0 * np.exp(0.0003 * t + 1.15 * semi_wave + np.cumsum(rng.normal(0, 0.018, n_bars)))

    mu_wave = 0.52 * np.sin(2 * np.pi * t / 420.0) + 0.18 * np.sin(2 * np.pi * t / 145.0)
    jumps = np.zeros(n_bars)
    earnings_days = np.arange(63, n_bars, 63)
    jumps[earnings_days] = rng.normal(0.0, 0.06, len(earnings_days))
    mu_close = 35.0 * np.exp(0.0006 * t + mu_wave + np.cumsum(rng.normal(0, 0.018, n_bars) + jumps))

    span = np.abs(rng.normal(0.020, 0.009, n_bars)) + np.abs(jumps) * 0.5
    mu_open = np.roll(mu_close, 1) * (1.0 + rng.normal(0, 0.005, n_bars))
    mu_open[0] = mu_close[0] * 0.99
    mu_high = np.maximum(mu_open, mu_close) * (1.0 + span * rng.uniform(0.3, 0.9, n_bars))
    mu_low = np.minimum(mu_open, mu_close) * (1.0 - span * rng.uniform(0.3, 0.9, n_bars))
    ret_abs = np.abs(pd.Series(mu_close).pct_change().fillna(0.0).to_numpy())
    mu_vol = (18_000_000 * (1.0 + 16.0 * ret_abs) * rng.lognormal(0.0, 0.25, n_bars)).astype(float)

    mu_df = pd.DataFrame(
        {"Open": mu_open, "High": mu_high, "Low": mu_low, "Close": mu_close, "Volume": mu_vol},
        index=dates,
    )
    mu_df.index.name = "Date"

    def wrap_peer(arr: np.ndarray) -> pd.DataFrame:
        d = pd.DataFrame(
            {"Open": arr, "High": arr * 1.01, "Low": arr * 0.99, "Close": arr, "Volume": 5_000_000.0},
            index=dates,
        )
        d.index.name = "Date"
        return d

    peers = {
        "SOXX": wrap_peer(soxx_close),
        "WDC": wrap_peer(wdc_close),
        "NVDA": wrap_peer(nvda_close),
        "HYG": wrap_peer(hyg_close),
        "IEF": wrap_peer(ief_close),
    }
    return mu_df, peers


# ---------------------------------------------------------------------------
# 2. Triple-Barrier Forward Payoff Labeling & Ground-Truth Pivots
# ---------------------------------------------------------------------------

def compute_triple_barrier_targets(
    df: pd.DataFrame,
    atr: pd.Series,
    horizon: int = TB_HORIZON_DAYS,
    upper_mult: float = TB_UPPER_ATR,
    lower_mult: float = TB_LOWER_ATR,
) -> pd.DataFrame:
    """
    Compute Triple-Barrier forward outcomes (in ATR units) for bars `0 .. N-1`.
    Used ONLY with `>= PURGE_EMBARGO_BARS` lag when training or scoring models.
    """
    closes = df["Close"].to_numpy(dtype=float)
    highs = df["High"].to_numpy(dtype=float)
    lows = df["Low"].to_numpy(dtype=float)
    atrs = atr.to_numpy(dtype=float)
    n = len(df)

    tb_label = np.full(n, np.nan)
    atr_payoff = np.full(n, np.nan)
    fwd_20d_pct = np.full(n, np.nan)

    for i in range(n - horizon):
        c0 = closes[i]
        a0 = atrs[i]
        if np.isnan(a0) or a0 <= 0:
            continue

        up_bar = c0 + upper_mult * a0
        dn_bar = c0 - lower_mult * a0
        fwd_20d_pct[i] = ((closes[i + horizon] / c0) - 1.0) * 100.0

        hit = 0
        payoff = (closes[i + horizon] - c0) / a0
        for k in range(1, horizon + 1):
            hit_up = highs[i + k] >= up_bar
            hit_dn = lows[i + k] <= dn_bar
            if hit_up and not hit_dn:
                hit = 1
                payoff = upper_mult
                break
            if hit_dn and not hit_up:
                hit = -1
                payoff = -lower_mult
                break
            if hit_up and hit_dn:
                if closes[i + k] >= c0:
                    hit = 1
                    payoff = upper_mult
                else:
                    hit = -1
                    payoff = -lower_mult
                break

        if hit == 0:
            if payoff >= 0.75:
                hit = 1
            elif payoff <= -0.75:
                hit = -1

        tb_label[i] = float(hit)
        atr_payoff[i] = float(np.clip(payoff, -2.2, 2.5))

    return pd.DataFrame(
        {"TB_Label": tb_label, "ATR_Payoff": atr_payoff, "Fwd_20d_Pct": fwd_20d_pct},
        index=df.index,
    )


def detect_local_pivots(
    df: pd.DataFrame,
    window: int = 15,
    min_swing_pct: float = 0.12,
    cooldown: int = 10,
) -> pd.DataFrame:
    highs = df["High"].to_numpy()
    lows = df["Low"].to_numpy()
    closes = df["Close"].to_numpy()
    n = len(df)

    is_top = np.zeros(n, dtype=bool)
    is_bottom = np.zeros(n, dtype=bool)
    last_top_idx = -cooldown - 1
    last_bot_idx = -cooldown - 1

    for i in range(window, n - window):
        if highs[i] == np.max(highs[i - window : i + window + 1]) and (i - last_top_idx) >= cooldown:
            fwd_min = np.min(lows[i + 1 : min(n, i + 2 * window + 1)])
            prior_min = np.min(lows[max(0, i - 2 * window) : i])
            if (highs[i] - fwd_min) / highs[i] >= min_swing_pct and (highs[i] - prior_min) / highs[i] >= min_swing_pct * 0.75:
                is_top[i] = True
                last_top_idx = i

        if lows[i] == np.min(lows[i - window : i + window + 1]) and (i - last_bot_idx) >= cooldown:
            fwd_max = np.max(highs[i + 1 : min(n, i + 2 * window + 1)])
            prior_max = np.max(highs[max(0, i - 2 * window) : i])
            if (fwd_max - lows[i]) / lows[i] >= min_swing_pct and (prior_max - lows[i]) / prior_max >= min_swing_pct * 0.75:
                is_bottom[i] = True
                last_bot_idx = i

    return pd.DataFrame(
        {"Close": closes, "Is_Local_Top": is_top, "Is_Local_Bottom": is_bottom},
        index=df.index,
    )


# ---------------------------------------------------------------------------
# 3. Causal Technical + Cross-Asset Lead-Lag Feature Pool
# ---------------------------------------------------------------------------

def wilder_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    return (100.0 - (100.0 / (1.0 + rs))).fillna(50.0)


def causal_live_weekly_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    weekly_close = close.resample("W-FRI").last().dropna()
    w_delta = weekly_close.diff()
    w_avg_gain = w_delta.clip(lower=0.0).ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    w_avg_loss = (-w_delta.clip(upper=0.0)).ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    prior_fri = close.index.to_period("W-FRI").start_time - pd.Timedelta(days=3)
    w_state = pd.DataFrame({"w_close": weekly_close, "w_avg_gain": w_avg_gain, "w_avg_loss": w_avg_loss})
    daily_frame = pd.DataFrame({"Close": close, "prior_fri": prior_fri}, index=close.index)
    merged = pd.merge_asof(
        daily_frame.sort_values("prior_fri"),
        w_state.sort_index(),
        left_on="prior_fri",
        right_index=True,
        direction="backward",
    ).reindex(close.index)

    live_delta = merged["Close"] - merged["w_close"]
    lg = (merged["w_avg_gain"] * (period - 1) + live_delta.clip(lower=0.0)) / period
    ll = (merged["w_avg_loss"] * (period - 1) + (-live_delta).clip(lower=0.0)) / period
    return (100.0 - (100.0 / (1.0 + (lg / ll.replace(0.0, np.nan))))).fillna(50.0)


def compute_adx(df: pd.DataFrame, period: int = 14) -> Tuple[pd.Series, pd.Series, pd.Series]:
    high, low, close = df["High"], df["Low"], df["Close"]
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = pd.Series(np.where((up_move > down_move) & (up_move > 0), up_move, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down_move > up_move) & (down_move > 0), down_move, 0.0), index=df.index)
    tr = pd.concat([(high - low), (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    plus_di = 100.0 * (plus_dm.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean() / atr)
    minus_di = 100.0 * (minus_dm.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean() / atr)
    dx = 100.0 * ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan))
    return dx.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean(), plus_di, minus_di


def compute_vwap_lines(df: pd.DataFrame) -> Tuple[pd.Series, pd.Series]:
    tp = (df["High"] + df["Low"] + df["Close"]) / 3.0
    vol = df["Volume"].replace(0.0, 1.0)
    pv = tp * vol
    roll_vwap = (pv.rolling(20, min_periods=1).sum() / vol.rolling(20, min_periods=1).sum()).to_numpy()
    rvol = vol / vol.rolling(20, min_periods=5).mean()
    is_anchor = ((df["Close"].pct_change().abs().fillna(0.0) >= 0.06) & (rvol >= 1.8)).to_numpy()

    tp_arr, vol_arr = tp.to_numpy(), vol.to_numpy()
    ev_arr = np.full(len(df), np.nan)
    tac_arr = np.full(len(df), np.nan)
    cum_pv, cum_v, age = 0.0, 0.0, 0

    for i in range(len(df)):
        if i == 0 or is_anchor[i]:
            cum_pv, cum_v, age = tp_arr[i] * vol_arr[i], vol_arr[i], 0
        else:
            cum_pv += tp_arr[i] * vol_arr[i]
            cum_v += vol_arr[i]
            age += 1
        ev = cum_pv / cum_v if cum_v > 0 else tp_arr[i]
        ev_arr[i] = ev
        if age <= 25:
            tac_arr[i] = ev
        elif age >= 35:
            tac_arr[i] = roll_vwap[i]
        else:
            w = (age - 25) / 10.0
            tac_arr[i] = (1.0 - w) * ev + w * roll_vwap[i]

    return pd.Series(ev_arr, index=df.index), pd.Series(tac_arr, index=df.index)


def rolling_zscore(s: pd.Series, window: int = 252) -> pd.Series:
    mean = s.rolling(window, min_periods=40).mean()
    std = s.rolling(window, min_periods=40).std().replace(0.0, np.nan)
    return ((s - mean) / std).clip(-3.0, 3.0).fillna(0.0)


def build_feature_matrix(
    mu_df: pd.DataFrame,
    peers: Dict[str, pd.DataFrame],
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, List[str]]]:
    base = mu_df.copy()
    close, high, low = base["Close"], base["High"], base["Low"]
    vol = base["Volume"].replace(0.0, np.nan).ffill().fillna(1.0)

    base["EMA21"] = close.ewm(span=21, adjust=False).mean()
    base["SMA50"] = close.rolling(50, min_periods=50).mean()
    base["SMA200"] = close.rolling(200, min_periods=200).mean()
    tr = pd.concat([(high - low), (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    base["ATR14"] = tr.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    base["RSI14"] = wilder_rsi(close, 14)
    base["Weekly_RSI14"] = causal_live_weekly_rsi(close, 14)
    base["ADX14"], base["Plus_DI14"], base["Minus_DI14"] = compute_adx(base, 14)
    base["Event_AVWAP"], base["Tactical_VWAP"] = compute_vwap_lines(base)
    base["SMA200_Ext"] = (close - base["SMA200"]) / base["SMA200"]

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    base["MACD_Hist"] = macd - macd.ewm(span=9, adjust=False).mean()

    bb_mid = close.rolling(20, min_periods=20).mean()
    bb_std = close.rolling(20, min_periods=20).std()
    base["BB_PctB"] = (close - (bb_mid - 2 * bb_std)) / (4 * bb_std).replace(0.0, np.nan)
    base["RVOL20"] = vol / vol.rolling(20, min_periods=10).mean()
    base["OBV"] = (np.sign(close.diff().fillna(0.0)) * vol).cumsum()

    ret1d = close.pct_change().fillna(0.0)
    rv20 = ret1d.rolling(20, min_periods=10).std().replace(0.0, np.nan)
    rv60 = ret1d.rolling(60, min_periods=20).std().replace(0.0, np.nan)
    atr_safe = base["ATR14"].replace(0.0, np.nan)

    feats: Dict[str, pd.Series] = {}
    feats["MU_EMA21_vs_SMA50"] = rolling_zscore((base["EMA21"] - base["SMA50"]) / atr_safe)
    feats["MU_SMA50_Slope10d"] = rolling_zscore((base["SMA50"] - base["SMA50"].shift(10)) / atr_safe)
    feats["MU_Tactical_VWAP_Dist"] = rolling_zscore((close - base["Tactical_VWAP"]) / atr_safe)

    hh40 = high.rolling(40, min_periods=20).max()
    ll40 = low.rolling(40, min_periods=20).min()
    feats["MU_Donchian40_Pos"] = (((close - ll40) / (hh40 - ll40).replace(0.0, np.nan)) * 2.0 - 1.0).fillna(0.0)
    feats["MU_VolAdj_Mom20d"] = rolling_zscore(close.pct_change(20) / (rv20 * np.sqrt(20)))
    feats["MU_VolAdj_Mom60d"] = rolling_zscore(close.pct_change(60) / (rv60 * np.sqrt(60)))
    feats["MU_OBV_Slope20d"] = rolling_zscore(base["OBV"] - base["OBV"].shift(20))
    feats["MU_MACD_Hist_Z"] = rolling_zscore(base["MACD_Hist"] / atr_safe)
    feats["MU_Vol_Compression"] = rolling_zscore(-(rv20 / rv60))

    def peer_close(sym: str) -> Optional[pd.Series]:
        if sym in peers and not peers[sym].empty:
            s = peers[sym]["Close"].reindex(base.index).ffill()
            if s.notna().sum() > 100:
                return s
        return None

    soxx = peer_close("SOXX")
    if soxx is not None:
        base["RS_SOXX"] = close / soxx.replace(0.0, np.nan)
        soxx_vol = soxx.pct_change().rolling(20, min_periods=10).std().replace(0.0, np.nan)
        feats["Lead_SOXX_Trend50d"] = rolling_zscore((soxx - soxx.rolling(50).mean()) / soxx.rolling(50).mean())
        feats["Lead_SOXX_Mom20d"] = rolling_zscore(soxx.pct_change(20) / (soxx_vol * np.sqrt(20)))
        feats["Lead_MU_vs_SOXX_RS20d"] = rolling_zscore(base["RS_SOXX"].pct_change(20))

    wdc = peer_close("WDC")
    if wdc is not None:
        wdc_vol = wdc.pct_change().rolling(20, min_periods=10).std().replace(0.0, np.nan)
        feats["Lead_WDC_PeerMom20d"] = rolling_zscore(wdc.pct_change(20) / (wdc_vol * np.sqrt(20)))
        feats["Lead_WDC_vs_MU_5d"] = rolling_zscore(wdc.pct_change(5) - close.pct_change(5))

    nvda = peer_close("NVDA")
    if nvda is not None:
        nvda_vol = nvda.pct_change().rolling(20, min_periods=10).std().replace(0.0, np.nan)
        feats["Lead_NVDA_AIMom20d"] = rolling_zscore(nvda.pct_change(20) / (nvda_vol * np.sqrt(20)))

    hyg = peer_close("HYG")
    ief = peer_close("IEF")
    if hyg is not None and ief is not None:
        credit_ratio = hyg / ief.replace(0.0, np.nan)
        feats["Macro_Credit_HYG_IEF_20d"] = rolling_zscore(credit_ratio.pct_change(20))
        feats["Macro_Rates_IEF_20d"] = rolling_zscore(ief.pct_change(20))

    X_feat = pd.DataFrame(feats, index=base.index).fillna(0.0)

    bar_loc = ((close - low) / (high - low).replace(0.0, np.nan)).fillna(0.5)
    near_hi = high >= 0.985 * high.rolling(20, min_periods=20).max()
    near_lo = low <= 1.015 * low.rolling(20, min_periods=20).min()

    bb_top = (base["BB_PctB"].shift(1) > 1.0) & (base["BB_PctB"] < 0.92)
    bb_bot = (base["BB_PctB"].shift(1) < 0.0) & (base["BB_PctB"] > 0.08)
    rvol_top = near_hi & (base["RVOL20"] >= 1.75) & (bar_loc <= 0.40)
    rvol_bot = near_lo & (base["RVOL20"] >= 1.75) & (bar_loc >= 0.60)
    hist_p90 = base["MACD_Hist"].rolling(252, min_periods=60).quantile(0.90)
    hist_p10 = base["MACD_Hist"].rolling(252, min_periods=60).quantile(0.10)
    macd_top = (base["MACD_Hist"].shift(1) >= hist_p90) & (base["MACD_Hist"] < base["MACD_Hist"].shift(1))
    macd_bot = (base["MACD_Hist"].shift(1) <= hist_p10) & (base["MACD_Hist"] > base["MACD_Hist"].shift(1))

    recent_tops: List[str] = []
    if bool(bb_top.iloc[-5:].any()):
        recent_tops.append("Bollinger_PctB_Reentry")
    if bool(rvol_top.iloc[-5:].any()):
        recent_tops.append("RVOL_Climax_Rejection")
    if bool(macd_top.iloc[-5:].any()):
        recent_tops.append("MACD_Hist_Peak_Flip")

    recent_bots: List[str] = []
    if bool(rvol_bot.iloc[-5:].any()):
        recent_bots.append("RVOL_Climax_Rejection")
    if bool(bb_bot.iloc[-5:].any()):
        recent_bots.append("Bollinger_PctB_Reentry")
    if bool(macd_bot.iloc[-5:].any()):
        recent_bots.append("MACD_Hist_Peak_Flip")

    return base, X_feat, {"top_badges": recent_tops, "bottom_badges": recent_bots}


# ---------------------------------------------------------------------------
# 4. Governor 1 (Signal IC Filter) & Governor 3 (Hysteresis Solid-Zone Gate)
# ---------------------------------------------------------------------------

def evaluate_signal_governor(
    X_feat: pd.DataFrame,
    targets: pd.DataFrame,
    as_of_idx: int,
    min_ic: float = 0.04,
) -> pd.DataFrame:
    end_train = as_of_idx - PURGE_EMBARGO_BARS
    if end_train <= 260:
        raise ValueError("Insufficient history for purged Signal Governor evaluation.")

    y_all = targets["ATR_Payoff"].iloc[220:end_train].to_numpy()
    valid_mask = ~np.isnan(y_all)
    y_clean = y_all[valid_mask]

    rec_start = max(220, end_train - 504)
    y_rec_raw = targets["ATR_Payoff"].iloc[rec_start:end_train].to_numpy()
    rec_mask = ~np.isnan(y_rec_raw)
    y_rec = y_rec_raw[rec_mask]

    rows: List[Dict[str, object]] = []
    for col in X_feat.columns:
        x_all = X_feat[col].iloc[220:end_train].to_numpy()[valid_mask]
        x_rec = X_feat[col].iloc[rec_start:end_train].to_numpy()[rec_mask]

        ic_full = float(spearmanr(x_all, y_clean).statistic) if np.std(x_all) > 1e-8 else 0.0
        ic_rec = float(spearmanr(x_rec, y_rec).statistic) if (len(y_rec) > 40 and np.std(x_rec) > 1e-8) else ic_full
        if np.isnan(ic_full):
            ic_full = 0.0
        if np.isnan(ic_rec):
            ic_rec = 0.0

        blended_ic = 0.45 * ic_full + 0.55 * ic_rec
        same_sign = (ic_full * ic_rec) >= -0.01
        is_active = (abs(blended_ic) >= min_ic) and same_sign

        source_group = (
            "Cross-Asset Lead-Lag"
            if col.startswith(("Lead_", "Macro_"))
            else "MU Internal Structure"
        )
        rows.append(
            {
                "feature": col,
                "source_group": source_group,
                "ic_full": round(ic_full, 4),
                "ic_recent_2y": round(ic_rec, 4),
                "blended_ic": round(blended_ic, 4),
                "governor_status": "ACTIVE_DRIVER" if is_active else "MUTED_DECAYED",
                "latest_z": round(float(X_feat[col].iloc[as_of_idx]), 2),
            }
        )

    sig_df = pd.DataFrame(rows).sort_values("blended_ic", key=lambda s: s.abs(), ascending=False).reset_index(drop=True)
    if (sig_df["governor_status"] == "ACTIVE_DRIVER").sum() < 4:
        sig_df.loc[:3, "governor_status"] = "ACTIVE_DRIVER"
    return sig_df


def apply_hysteresis_solid_zones(
    conviction: np.ndarray,
    closes: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    atrs: np.ndarray,
    enter_thresh: float = 0.26,
    exit_thresh: float = -0.10,
    chandelier_atr: float = 3.2,
    min_hold_bars: int = 8,
    chandelier_atr_series: Optional[np.ndarray] = None,
) -> List[str]:
    """Governor 3 (Stability Gate): Stateful Hysteresis + Chandelier ATR Stop filter.

    `chandelier_atr_series` (optional) supplies a causal per-bar Chandelier ATR multiplier;
    when None the scalar `chandelier_atr` is used, leaving existing frameworks unchanged.
    """
    n = len(conviction)
    states: List[str] = ["NEUTRAL"] * n
    curr_state = "NEUTRAL"
    bars_in_state = 0
    camp_peak = closes[0]
    camp_trough = closes[0]

    for i in range(n):
        s = float(conviction[i])
        c = float(closes[i])
        atr = float(atrs[i]) if not np.isnan(atrs[i]) and atrs[i] > 0 else c * 0.03
        chand_mult = float(chandelier_atr_series[i]) if chandelier_atr_series is not None else chandelier_atr
        bars_in_state += 1

        if curr_state == "UPTREND":
            camp_peak = max(camp_peak, float(highs[i]))
            chandelier_stop = camp_peak - chand_mult * atr
            stop_broken = c < chandelier_stop

            if bars_in_state >= min_hold_bars and (s <= exit_thresh or stop_broken):
                if s <= -enter_thresh:
                    curr_state = "DOWNTREND"
                    camp_trough = float(lows[i])
                else:
                    curr_state = "NEUTRAL"
                bars_in_state = 1

        elif curr_state == "DOWNTREND":
            camp_trough = min(camp_trough, float(lows[i]))
            chandelier_cover = camp_trough + chand_mult * atr
            cover_broken = c > chandelier_cover

            if bars_in_state >= min_hold_bars and (s >= -exit_thresh or cover_broken):
                if s >= enter_thresh:
                    curr_state = "UPTREND"
                    camp_peak = float(highs[i])
                else:
                    curr_state = "NEUTRAL"
                bars_in_state = 1

        else:
            if bars_in_state >= 5:
                if s >= enter_thresh:
                    curr_state = "UPTREND"
                    camp_peak = float(highs[i])
                    bars_in_state = 1
                elif s <= -enter_thresh:
                    curr_state = "DOWNTREND"
                    camp_trough = float(lows[i])
                    bars_in_state = 1

        states[i] = curr_state

    return states


# ---------------------------------------------------------------------------
# 5. Governor 2: Four Competing Frameworks in the Walk-Forward Model Arena
# ---------------------------------------------------------------------------

def run_competing_frameworks(
    base: pd.DataFrame,
    X_feat: pd.DataFrame,
    targets: pd.DataFrame,
    warmup: int = 260,
    refit_step: int = 20,
) -> Tuple[Dict[str, List[str]], Dict[str, np.ndarray]]:
    n = len(base)
    X_mat = X_feat.to_numpy(dtype=float)
    y_payoff = targets["ATR_Payoff"].to_numpy(dtype=float)
    closes = base["Close"].to_numpy(dtype=float)
    highs = base["High"].to_numpy(dtype=float)
    lows = base["Low"].to_numpy(dtype=float)
    atrs = base["ATR14"].to_numpy(dtype=float)
    cols = list(X_feat.columns)

    # --- Framework 1: Structural Trend / Donchian / Tactical-VWAP ---
    f1_cols = [c for c in ("MU_EMA21_vs_SMA50", "MU_SMA50_Slope10d", "MU_Tactical_VWAP_Dist", "MU_Donchian40_Pos") if c in cols]
    f1_conv = np.tanh(X_feat[f1_cols].mean(axis=1).to_numpy() * 0.75)

    # --- Framework 2: Purged Walk-Forward Cross-Asset Ridge Regression ML ---
    f2_raw_pred = np.zeros(n, dtype=float)
    weights = np.zeros(X_mat.shape[1], dtype=float)
    bias = 0.0
    l2_alpha = 80.0

    for t in range(warmup, n):
        if t == warmup or (t - warmup) % refit_step == 0:
            train_end = t - PURGE_EMBARGO_BARS
            train_start = max(220, train_end - 1260)
            if train_end > train_start + 60:
                X_tr = X_mat[train_start:train_end]
                y_tr = y_payoff[train_start:train_end]
                ok = ~np.isnan(y_tr)
                X_ok, y_ok = X_tr[ok], y_tr[ok]

                active_mask = np.zeros(X_mat.shape[1], dtype=bool)
                ic_vals = np.zeros(X_mat.shape[1], dtype=float)
                for j in range(X_mat.shape[1]):
                    if np.std(X_ok[:, j]) > 1e-8:
                        r = spearmanr(X_ok[:, j], y_ok).statistic
                        ic_vals[j] = 0.0 if np.isnan(r) else float(r)
                        if abs(ic_vals[j]) >= 0.04:
                            active_mask[j] = True
                if active_mask.sum() < 4:
                    top_idx = np.argsort(np.abs(ic_vals))[-4:]
                    active_mask[top_idx] = True

                X_sub = X_ok[:, active_mask]
                x_mean = X_sub.mean(axis=0)
                y_mean = float(y_ok.mean())
                Xc = X_sub - x_mean
                yc = y_ok - y_mean
                A = Xc.T @ Xc + l2_alpha * np.eye(X_sub.shape[1])
                w_sub = np.linalg.solve(A, Xc.T @ yc)

                weights = np.zeros(X_mat.shape[1], dtype=float)
                weights[active_mask] = w_sub
                bias = y_mean - float(x_mean @ w_sub)

        f2_raw_pred[t] = float(X_mat[t] @ weights + bias)

    # Zero-centered rolling RMS scaling preserves exact +/- expected-payoff sign while adapting to L2 shrinkage
    pred_s = pd.Series(f2_raw_pred, index=base.index)
    rolling_rms = np.sqrt((pred_s ** 2).rolling(252, min_periods=40).mean()).replace(0.0, np.nan).bfill().fillna(0.5)
    f2_conv = np.tanh((pred_s / rolling_rms).to_numpy() * 0.55)
    f2_conv[:warmup] = 0.0

    # --- Framework 3: Volatility & Cross-Asset Breadth Markov Filter ---
    breadth_pref = [
        c for c in (
            "Lead_SOXX_Trend50d",
            "Lead_SOXX_Mom20d",
            "Lead_WDC_PeerMom20d",
            "Lead_NVDA_AIMom20d",
            "Macro_Credit_HYG_IEF_20d",
            "MU_VolAdj_Mom20d",
            "MU_OBV_Slope20d",
        )
        if c in cols
    ]
    breadth_drive = X_feat[breadth_pref].mean(axis=1).to_numpy()
    f3_conv = np.zeros(n, dtype=float)
    log_odds = 0.0
    persistence = 0.92
    for t in range(1, n):
        log_odds = persistence * log_odds + (1.0 - persistence) * float(breadth_drive[t]) * 1.4
        f3_conv[t] = float(np.tanh(log_odds))

    # --- Framework 4: Adaptive Purged-EV Meta-Ensemble of F1, F2, F3 ---
    base_convs = np.vstack([f1_conv, f2_conv, f3_conv])
    f4_conv = np.zeros(n, dtype=float)
    ens_w = np.array([1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0])

    for t in range(warmup, n):
        if t == warmup or (t - warmup) % refit_step == 0:
            ev_end = t - PURGE_EMBARGO_BARS
            ev_start = max(warmup, ev_end - 252)
            if ev_end > ev_start + 40:
                scores = np.zeros(3, dtype=float)
                y_slice = y_payoff[ev_start:ev_end]
                ok = ~np.isnan(y_slice)
                for m_i in range(3):
                    pos = np.sign(np.where(np.abs(base_convs[m_i, ev_start:ev_end]) >= 0.20, base_convs[m_i, ev_start:ev_end], 0.0))
                    scores[m_i] = max(0.05, float(np.mean(pos[ok] * y_slice[ok])) + 0.25)
                ens_w = scores / np.sum(scores)
        f4_conv[t] = float(ens_w @ base_convs[:, t])

    # --- Framework 5: Credit/Memory-Peer Gated Chandelier (sign-constrained, non-inverting) ---
    trend_cols = [
        c for c in ("MU_EMA21_vs_SMA50", "MU_SMA50_Slope10d", "MU_Tactical_VWAP_Dist", "MU_Donchian40_Pos", "MU_VolAdj_Mom20d")
        if c in cols
    ]
    gate_cols = [
        c for c in ("Macro_Credit_HYG_IEF_20d", "Lead_WDC_PeerMom20d", "Lead_WDC_vs_MU_5d", "Lead_MU_vs_SOXX_RS20d")
        if c in cols
    ]
    X_trend = X_feat[trend_cols].to_numpy(dtype=float) if trend_cols else np.zeros((n, 0), dtype=float)
    X_gate = X_feat[gate_cols].to_numpy(dtype=float) if gate_cols else np.zeros((n, 0), dtype=float)

    def purged_blended_ic(X_sub: np.ndarray, end_train: int) -> np.ndarray:
        """Blended (0.45 full + 0.55 recent-2Y) Spearman IC strictly on bars [220 : end_train)."""
        out = np.zeros(X_sub.shape[1], dtype=float)
        if end_train <= 220 + 60:
            return out
        y_full = y_payoff[220:end_train]
        ok_full = ~np.isnan(y_full)
        rec_start = max(220, end_train - 504)
        y_rec = y_payoff[rec_start:end_train]
        ok_rec = ~np.isnan(y_rec)
        for j in range(X_sub.shape[1]):
            x_full = X_sub[220:end_train, j][ok_full]
            x_rec = X_sub[rec_start:end_train, j][ok_rec]
            ic_full = float(spearmanr(x_full, y_full[ok_full]).statistic) if np.std(x_full) > 1e-8 else 0.0
            ic_2y = (
                float(spearmanr(x_rec, y_rec[ok_rec]).statistic)
                if (ok_rec.sum() > 40 and np.std(x_rec) > 1e-8)
                else ic_full
            )
            ic_full = 0.0 if np.isnan(ic_full) else ic_full
            ic_2y = 0.0 if np.isnan(ic_2y) else ic_2y
            out[j] = 0.45 * ic_full + 0.55 * ic_2y
        return out

    w_trend = np.full(X_trend.shape[1], 1.0 / max(1, X_trend.shape[1]), dtype=float)
    g_gate = np.full(X_gate.shape[1], 1.0 / max(1, X_gate.shape[1]), dtype=float)
    raw_trend = np.zeros(n, dtype=float)
    gate = np.zeros(n, dtype=float)
    f5_conv = np.zeros(n, dtype=float)
    f5_chand_atr = np.full(n, 3.2, dtype=float)

    for t in range(warmup, n):
        if t == warmup or (t - warmup) % refit_step == 0:
            end_train = t - PURGE_EMBARGO_BARS
            if X_trend.shape[1] > 0:
                w_raw = 0.15 + np.maximum(0.0, purged_blended_ic(X_trend, end_train))
                w_trend = w_raw / np.sum(w_raw)
            if X_gate.shape[1] > 0:
                g_raw = 0.10 + np.maximum(0.0, purged_blended_ic(X_gate, end_train))
                g_gate = g_raw / np.sum(g_raw)
            assert (w_trend >= 0).all(), "F5 trend weights must be non-negative (no contrarian inversion)."
            assert (g_gate >= 0).all(), "F5 gate weights must be non-negative (non-inverting gate)."

        rt = float(np.tanh(float(X_trend[t] @ w_trend) * 0.78)) if X_trend.shape[1] > 0 else 0.0
        gt = float(np.tanh(float(X_gate[t] @ g_gate) * 0.65)) if X_gate.shape[1] > 0 else 0.0
        raw_trend[t] = rt
        gate[t] = gt

        # Conviction damping: the gate scales magnitude but can never flip the trend sign.
        if rt >= 0.0:
            if gt >= 0.0:
                cv = min(1.0, rt * (1.0 + 0.20 * gt))
            else:
                cv = rt * max(0.35, 1.0 + 0.65 * gt)
        else:
            if gt <= 0.0:
                cv = max(-1.0, rt * (1.0 + 0.20 * abs(gt)))
            else:
                cv = rt * max(0.35, 1.0 - 0.65 * gt)
        f5_conv[t] = cv

        # Dynamic Chandelier: tighten on credit/peer divergence, loosen on confirmation.
        if (rt >= 0.0 and gt < -0.20) or (rt < 0.0 and gt > 0.20):
            f5_chand_atr[t] = max(2.1, 3.2 - 1.1 * abs(gt))
        elif rt * gt > 0.10:
            f5_chand_atr[t] = min(3.5, 3.2 + 0.3 * abs(gt))

    f5_conv[:warmup] = 0.0

    conv_map = {
        "F1_Chandelier_Trend": f1_conv,
        "F2_CrossAsset_RidgeML": f2_conv,
        "F3_VolRegime_Markov": f3_conv,
        "F4_Adaptive_MetaEnsemble": f4_conv,
        "F5_CreditPeer_GatedChandelier": f5_conv,
    }
    chand_series_map: Dict[str, Optional[np.ndarray]] = {
        "F5_CreditPeer_GatedChandelier": f5_chand_atr,
    }

    regimes_map: Dict[str, List[str]] = {}
    for name, c_arr in conv_map.items():
        regimes_map[name] = apply_hysteresis_solid_zones(
            c_arr, closes, highs, lows, atrs, chandelier_atr_series=chand_series_map.get(name)
        )

    return regimes_map, conv_map


@dataclass
class FrameworkStanding:
    framework: str
    net_ev_1y_atr: float
    net_ev_3y_atr: float
    profit_factor_1y: float
    directional_win_1y_pct: float
    flips_1y: int
    avg_campaign_days_1y: float
    tournament_score: float
    current_call: str
    current_campaign_day: int


def score_framework_arena(
    regimes_map: Dict[str, List[str]],
    targets: pd.DataFrame,
    incumbent_champion: Optional[str] = None,
) -> Tuple[pd.DataFrame, str, str]:
    n = len(targets)
    eval_end = n - PURGE_EMBARGO_BARS
    win_1y_start = max(260, eval_end - 252)
    win_3y_start = max(260, eval_end - 756)

    y_pay = targets["ATR_Payoff"].to_numpy(dtype=float)

    def eval_window(states: List[str], lo: int, hi: int) -> Tuple[float, float, float, int, float]:
        if hi <= lo + 20:
            return 0.0, 1.0, 50.0, 0, 20.0
        sub_s = states[lo:hi]
        sub_y = y_pay[lo:hi]
        pos = np.array([1.0 if s == "UPTREND" else (-1.0 if s == "DOWNTREND" else 0.0) for s in sub_s])
        ok = ~np.isnan(sub_y)
        pnl = pos[ok] * sub_y[ok]

        flips = sum(1 for k in range(1, len(sub_s)) if sub_s[k] != sub_s[k - 1])
        net_ev = float(np.mean(pnl)) - (flips * FLIP_PENALTY_ATR) / max(1.0, float(len(sub_s)) / 5.0)

        active_pnl = pnl[pos[ok] != 0]
        gross_win = float(np.sum(active_pnl[active_pnl > 0]))
        gross_loss = float(np.abs(np.sum(active_pnl[active_pnl < 0])))
        pf = (gross_win / gross_loss) if gross_loss > 1e-6 else (2.5 if gross_win > 0 else 1.0)
        pf = float(np.clip(pf, 0.2, 4.0))
        dir_win = (float(np.mean(active_pnl > 0)) * 100.0) if len(active_pnl) > 0 else 0.0
        avg_camp = float(len(sub_s)) / float(flips + 1)
        return net_ev, pf, dir_win, flips, avg_camp

    standings: List[FrameworkStanding] = []
    for name, states in regimes_map.items():
        ev1, pf1, win1, flips1, camp1 = eval_window(states, win_1y_start, eval_end)
        ev3, _, _, _, _ = eval_window(states, win_3y_start, eval_end)

        t_score = (0.60 * ev1 + 0.40 * ev3) * 100.0 + 15.0 * (pf1 - 1.0) + min(camp1 * 0.25, 10.0)

        curr_call = states[-1]
        camp_days = 1
        for k in range(len(states) - 2, -1, -1):
            if states[k] == curr_call:
                camp_days += 1
            else:
                break

        standings.append(
            FrameworkStanding(
                framework=name,
                net_ev_1y_atr=round(ev1, 3),
                net_ev_3y_atr=round(ev3, 3),
                profit_factor_1y=round(pf1, 2),
                directional_win_1y_pct=round(win1, 1),
                flips_1y=int(flips1),
                avg_campaign_days_1y=round(camp1, 1),
                tournament_score=round(float(t_score), 2),
                current_call=curr_call,
                current_campaign_day=int(camp_days),
            )
        )

    arena_df = pd.DataFrame([s.__dict__ for s in standings]).sort_values(
        "tournament_score", ascending=False
    ).reset_index(drop=True)

    top_challenger = str(arena_df.loc[0, "framework"])
    top_score = float(arena_df.loc[0, "tournament_score"])

    champion = top_challenger
    gov_action = f"PROMOTED_OR_CONFIRMED:{top_challenger}"

    if incumbent_champion and incumbent_champion in set(arena_df["framework"]):
        inc_score = float(arena_df.loc[arena_df["framework"] == incumbent_champion, "tournament_score"].iloc[0])
        if incumbent_champion != top_challenger and (top_score - inc_score) < 4.0:
            champion = incumbent_champion
            gov_action = f"RETAINED_INCUMBENT:{incumbent_champion} (challenger {top_challenger} within 4.0-pt buffer)"
        elif incumbent_champion != top_challenger:
            gov_action = f"BENCHED_{incumbent_champion}_PROMOTED_{top_challenger} (+{top_score - inc_score:.1f} pts)"

    champ_row = arena_df.loc[arena_df["framework"] == champion].iloc[0]
    if float(champ_row["profit_factor_1y"]) < 0.90 and float(champ_row["net_ev_3y_atr"]) < 0.0:
        gov_action += " | WARNING: ALL_MODELS_LOW_EDGE_CONSIDER_STAND_DOWN"

    return arena_df, champion, gov_action


# ---------------------------------------------------------------------------
# 6. Free Gemini API Executive Report Generator + Deterministic Fallback
# ---------------------------------------------------------------------------

def call_gemini_free_api(prompt_text: str, api_key: str, preferred_model: Optional[str] = None) -> Tuple[Optional[str], str]:
    models_to_try = [preferred_model] + GEMINI_FREE_MODELS if preferred_model else list(GEMINI_FREE_MODELS)
    seen = set()
    ordered_models = [m for m in models_to_try if m and not (m in seen or seen.add(m))]

    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt_text}]}],
            "generationConfig": {"temperature": 0.25, "maxOutputTokens": 2500},
        }
    ).encode("utf-8")

    backoff_delays = (3, 8, 16)
    transient_http_codes = {429, 500, 502, 503, 504}
    last_err = ""
    for model_idx, model_id in enumerate(ordered_models):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent"
        for attempt, delay in enumerate(backoff_delays):
            req = urllib.request.Request(
                url,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": api_key,
                    "User-Agent": "MU-SelfEvolving-v3/3.0",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                candidates = data.get("candidates") or []
                if candidates:
                    finish_reason = candidates[0].get("finishReason", "STOP")
                    parts = candidates[0].get("content", {}).get("parts") or []
                    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                    if finish_reason == "MAX_TOKENS" or len(text) < 160:
                        last_err = f"{model_id} -> truncated ({finish_reason}, {len(text)} chars)"
                        if attempt < len(backoff_delays) - 1 or model_idx < len(ordered_models) - 1:
                            time.sleep(delay)
                        continue
                    return text, model_id
                last_err = f"{model_id} -> empty response payload"
                break
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")[:240]
                last_err = f"{model_id} -> HTTP {exc.code}: {body}"
                if exc.code in transient_http_codes:
                    if attempt < len(backoff_delays) - 1 or model_idx < len(ordered_models) - 1:
                        time.sleep(delay)
                    continue
                break
            except urllib.error.URLError as exc:
                last_err = f"{model_id} -> {exc}"
                if attempt < len(backoff_delays) - 1 or model_idx < len(ordered_models) - 1:
                    time.sleep(delay)
                continue
            except Exception as exc:
                last_err = f"{model_id} -> {exc}"
                break

    sanitized_err = " ".join(str(last_err).split())[:140]
    return None, sanitized_err


def generate_daily_executive_report(
    out_dir: Path,
    regime_state: Dict[str, object],
    arena_df: pd.DataFrame,
    sig_df: pd.DataFrame,
    gov_action: str,
    gemini_key: str = "",
    gemini_model: Optional[str] = None,
) -> Path:
    active_sigs = sig_df[sig_df["governor_status"] == "ACTIVE_DRIVER"]
    muted_sigs = sig_df[sig_df["governor_status"] == "MUTED_DECAYED"]
    champ_name = str(regime_state["champion_framework"])
    champ_row = arena_df[arena_df["framework"] == champ_name].iloc[0]

    ai_commentary = ""
    used_model = "Deterministic-Fallback (No GEMINI_API_KEY set)"
    api_err = ""

    if gemini_key:
        summary_context = {
            "date": regime_state["as_of_date"],
            "mu_close": regime_state["close"],
            "champion_framework": champ_name,
            "governor_decision": gov_action,
            "live_regime": regime_state["regime"],
            "campaign_day": int(champ_row["current_campaign_day"]),
            "tactical_sizing_note": regime_state.get("tactical_sizing_note", "None"),
            "arena_standings": arena_df.to_dict(orient="records"),
            "top_active_signals": active_sigs.head(6).to_dict(orient="records"),
            "muted_signals": muted_sigs["feature"].tolist(),
        }
        prompt = (
            "You are a senior quantitative portfolio strategist auditing an automated daily "
            "self-evolving Micron ($MU) regime system with three governors (Signal Governor, "
            "Framework Governor, Stability Governor). Write a concise 4-bullet executive brief "
            "(under 220 words, plain Markdown bullets, no hype, cite exact numbers from JSON) covering:\n"
            "1. Today's Champion call, solid campaign duration, and expected-value edge.\n"
            "2. What cross-asset lead-lag vs internal $MU signals are driving the call.\n"
            "3. Framework Arena status (why the Champion leads Challengers & whipsaw stability).\n"
            "4. Any emerging risk or next Challenger/feature idea to test if edge narrows.\n\n"
            f"TELEMETRY JSON:\n{json.dumps(summary_context, indent=2)}"
        )
        text, model_or_err = call_gemini_free_api(prompt, gemini_key, gemini_model)
        if text:
            ai_commentary = text
            used_model = f"Gemini API ({model_or_err})"
        else:
            api_err = " ".join(str(model_or_err).split())[:140]
            used_model = f"Deterministic-Fallback ({api_err})"

    if not ai_commentary:
        top3_feats = ", ".join(
            f"`{r.feature}` (IC={r.blended_ic:+.3f}, z={r.latest_z:+.2f})"
            for r in active_sigs.head(3).itertuples()
        )
        fallback_bullets = [
            f"- **Active Campaign**: `{champ_name}` holds **{regime_state['regime']}** (Day {int(champ_row['current_campaign_day'])} of contiguous block) with 1Y OOS Net EV `{champ_row['net_ev_1y_atr']:+.3f} ATR` and Profit Factor `{champ_row['profit_factor_1y']:.2f}`.",
            f"- **Leading Signal Drivers**: Signal Governor kept `{len(active_sigs)}/{len(sig_df)}` features active (muting `{len(muted_sigs)}` low-IC indicators); strongest active drivers are {top3_feats}.",
            f"- **Stability & Sizing**: Avg campaign length is `{champ_row['avg_campaign_days_1y']:.1f}` trading days (`{int(champ_row['flips_1y'])}` flips/yr). Tactical sizing note: `{regime_state.get('tactical_sizing_note', 'None')}`.",
        ]
        if not gemini_key:
            fallback_bullets.append(
                "- **Tip**: Add a free Google AI Studio `GEMINI_API_KEY` secret in GitHub Settings -> Secrets -> Actions to enable live Gemini narrative synthesis."
            )
        else:
            fallback_bullets.append(
                f"- **Gemini API Status**: Transient AI Studio error after 3-attempt backoff retries ({api_err}); rendered deterministic quantitative synthesis."
            )
        ai_commentary = "\n".join(fallback_bullets)

    md_lines = [
        f"# $MU Self-Evolving v3 Daily Governor Report — {regime_state['as_of_date']}",
        "",
        f"**Live Regime:** `{regime_state['regime']}` (Day `{int(champ_row['current_campaign_day'])}` of Solid Block) | "
        f"**$MU Close:** `${regime_state['close']}` | **Live Champion:** `{champ_name}`",
        f"**Framework Governor Action:** `{gov_action}`",
        f"**Tactical Sizing Badge (Non-Regime-Flipping):** `{regime_state.get('tactical_sizing_note', 'None')}`",
        "",
        f"## 1. Executive Synthesis ({used_model})",
        "",
        ai_commentary,
        "",
        "## 2. Framework Governor — Daily Champion vs. Challenger Arena (Purged OOS)",
        "",
        "| Framework | Live Call (Day) | 1Y Net EV (ATR) | 3Y Net EV (ATR) | 1Y Profit Factor | 1Y Win% | Flips/Yr | Avg Solid Block | Score |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in arena_df.itertuples():
        crown = " **(CHAMPION)**" if r.framework == champ_name else ""
        md_lines.append(
            f"| `{r.framework}`{crown} | `{r.current_call}` ({r.current_campaign_day}d) | "
            f"`{r.net_ev_1y_atr:+.3f}` | `{r.net_ev_3y_atr:+.3f}` | `{r.profit_factor_1y:.2f}` | "
            f"`{r.directional_win_1y_pct:.1f}%` | `{r.flips_1y}` | `{r.avg_campaign_days_1y:.1f}d` | `{r.tournament_score:.1f}` |"
        )

    md_lines.extend(
        [
            "",
            "## 3. Signal Governor — Rolling Out-of-Sample Information Coefficient (IC)",
            "",
            "| Feature | Group | Status | Blended IC | Recent 2Y IC | Latest Z-Score |",
            "| :--- | :--- | :--- | ---: | ---: | ---: |",
        ]
    )
    for r in sig_df.itertuples():
        md_lines.append(
            f"| `{r.feature}` | {r.source_group} | `{r.governor_status}` | "
            f"`{r.blended_ic:+.4f}` | `{r.ic_recent_2y:+.4f}` | `{r.latest_z:+.2f}` |"
        )

    report_path = out_dir / "daily_governor_report.md"
    report_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report_path


# ---------------------------------------------------------------------------
# 7. Ledger Upsert (Google Tasks Compatible) & v3 Solid-Zone Scorecard Plot
# ---------------------------------------------------------------------------

def code_commit() -> str:
    if os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    root = Path(__file__).resolve().parent
    if not (root / ".git").exists():
        return "unknown"
    try:
        # A modified script cannot be reproduced from the checkout's HEAD.
        subprocess.run(["git", "diff", "--quiet", "HEAD", "--", Path(__file__).name],
                       cwd=root, check=True, stderr=subprocess.DEVNULL)
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def price_fingerprint(ticker: str, prices: pd.DataFrame, peers: Dict[str, pd.DataFrame]) -> str:
    """Include symbols, dates and every normalized OHLCV input before alignment."""
    digest = hashlib.sha256()
    for symbol, frame in [(ticker, prices), *sorted(peers.items())]:
        digest.update(symbol.encode() + b"\0")
        digest.update(frame.to_csv(lineterminator="\n").encode())
    return digest.hexdigest()


def append_prediction_log(path: Path, state: dict, regimes_map: dict, conv_map: dict,
                          ticker: str, source: str, prices: pd.DataFrame, peers: dict) -> None:
    """Only the first GitHub batch per prediction date is official."""
    github = os.environ.get("GITHUB_ACTIONS") == "true"
    date = state["as_of_date"]
    fields = ["run_id", "run_utc", "prediction_date", "close", "model", "call",
              "conviction", "is_champion", "code_commit", "environment", "data_source",
              "price_sha256", "is_official"]
    run_id = uuid4().hex
    timestamp = datetime.now(timezone.utc).isoformat()
    commit = code_commit()
    fingerprint = price_fingerprint(ticker, prices, peers)

    with path.open("a+", newline="", encoding="utf-8") as log:
        if os.name == "posix":
            import fcntl
            fcntl.flock(log, fcntl.LOCK_EX | fcntl.LOCK_NB)
        log.seek(0)
        history = csv.DictReader(log)
        empty = history.fieldnames is None
        if not empty and history.fieldnames != fields:
            raise ValueError(f"Unexpected prediction log header in {path}")
        official = github and not any(
            row["prediction_date"] == date and row["environment"] == "github"
            for row in history
        )
        rows = [
            [run_id, timestamp, date, state["close"], name, states[-1],
             float(conv_map[name][-1]), name == state["champion_framework"], commit,
             "github" if github else "local", source, fingerprint, official]
            for name, states in regimes_map.items()
        ]
        log.seek(0, os.SEEK_END)
        writer = csv.writer(log, lineterminator="\n")
        if empty:
            writer.writerow(fields)
        writer.writerows(rows)


def update_prediction_ledger(
    ledger_path: Path,
    regime_state: Dict[str, object],
    base: pd.DataFrame,
    targets: pd.DataFrame,
) -> pd.DataFrame:
    row = {
        "Date": regime_state["as_of_date"],
        "Close": regime_state["close"],
        "Predicted_Regime": regime_state["regime"],
        "Trend_Score": regime_state["trend_score"],
        "RSI14": regime_state["rsi14"],
        "Weekly_RSI14": regime_state["weekly_rsi14"],
        "SMA200_Ext_Pct": regime_state["sma200_ext_pct"],
        "ADX14": regime_state["adx14"],
        "Top_Warnings": ";".join(regime_state["active_top_warnings_5d"]),
        "Bottom_Signals": ";".join(regime_state["active_bottom_signals_5d"]),
        "Fwd_5d_Pct": np.nan,
        "Fwd_20d_Pct": np.nan,
        "Evaluation_20d": "PENDING",
        "Post_Mortem_Tag": "",
    }
    cols_order = list(row.keys())

    if ledger_path.exists():
        df = pd.read_csv(ledger_path, dtype={"Post_Mortem_Tag": str}).fillna({"Post_Mortem_Tag": ""})
        for col in cols_order:
            if col not in df.columns:
                df[col] = "" if col == "Post_Mortem_Tag" else np.nan
        if row["Date"] in set(df["Date"].astype(str)):
            row["Post_Mortem_Tag"] = str(df.loc[df["Date"].astype(str) == row["Date"], "Post_Mortem_Tag"].iloc[0])
            df = df[df["Date"].astype(str) != row["Date"]]
        df = pd.concat([df[cols_order], pd.DataFrame([row])[cols_order]], ignore_index=True)
    else:
        df = pd.DataFrame([row])[cols_order]

    df = df.sort_values("Date").reset_index(drop=True)
    date_to_pos = {str(d.date()): idx for idx, d in enumerate(base.index)}
    closes = base["Close"].to_numpy(dtype=float)
    tb_pay = targets["ATR_Payoff"].to_numpy(dtype=float)
    n_bars = len(closes)

    for i in range(len(df)):
        pos = date_to_pos.get(str(df.loc[i, "Date"]))
        entry_c = float(df.loc[i, "Close"])
        if pos is not None:
            if pos + 5 < n_bars:
                df.loc[i, "Fwd_5d_Pct"] = round(((closes[pos + 5] / entry_c) - 1.0) * 100.0, 2)
            if pos + TB_HORIZON_DAYS < n_bars:
                ret20 = round(((closes[pos + TB_HORIZON_DAYS] / entry_c) - 1.0) * 100.0, 2)
                df.loc[i, "Fwd_20d_Pct"] = ret20
                reg = str(df.loc[i, "Predicted_Regime"])
                pay = float(tb_pay[pos]) if not np.isnan(tb_pay[pos]) else 0.0
                ok = (
                    (reg == "UPTREND" and (pay > 0.0 or ret20 > 0.0))
                    or (reg == "DOWNTREND" and (pay < 0.0 or ret20 < 0.0))
                    or (reg == "NEUTRAL" and abs(pay) <= 1.25)
                )
                df.loc[i, "Evaluation_20d"] = "ACCURATE" if ok else "INACCURATE_NEEDS_POSTMORTEM"

    df.to_csv(ledger_path, index=False)
    return df


def save_v3_scorecard_plot(
    base: pd.DataFrame,
    champ_states: List[str],
    champ_name: str,
    arena_df: pd.DataFrame,
    sig_df: pd.DataFrame,
    ledger_df: pd.DataFrame,
    out_path: Path,
    ticker: str = "MU",
    lookback_bars: int = 180,
) -> None:
    import matplotlib.gridspec as gridspec
    import matplotlib.patches as mpatches
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(13.8, 8.6), constrained_layout=True)
    gs = gridspec.GridSpec(2, 2, figure=fig, height_ratios=[1.45, 1.0])
    ax_price = fig.add_subplot(gs[0, :])
    ax_arena = fig.add_subplot(gs[1, 0])
    ax_sig = fig.add_subplot(gs[1, 1])

    start_i = max(260, len(base) - lookback_bars)
    sub = base.iloc[start_i:]
    dates = sub.index
    regs = champ_states[start_i:]

    regime_colors = {"UPTREND": "#bbf7d0", "NEUTRAL": "#fef08a", "DOWNTREND": "#fecaca"}
    span_start = 0
    for i in range(1, len(regs) + 1):
        if i == len(regs) or regs[i] != regs[span_start]:
            d0 = dates[span_start]
            d1 = dates[min(i, len(dates) - 1)]
            ax_price.axvspan(d0, d1, color=regime_colors.get(regs[span_start], "#e5e7eb"), alpha=0.40, lw=0)
            span_start = i

    ax_price.plot(dates, sub["Close"], color="#111827", lw=1.75, label=f"${ticker} Adj Close")
    if sub["SMA50"].notna().any():
        ax_price.plot(dates, sub["SMA50"], color="#2563eb", lw=1.15, ls="--", label="50-Day SMA")
    ax_price.plot(dates, sub["Tactical_VWAP"], color="#d97706", lw=1.1, alpha=0.9, label="Tactical VWAP")

    if not ledger_df.empty:
        led = ledger_df.copy()
        led["dt"] = pd.to_datetime(led["Date"], errors="coerce")
        led = led[led["dt"] >= dates[0]]
        pend = led[led["Evaluation_20d"] == "PENDING"]
        acc = led[led["Evaluation_20d"] == "ACCURATE"]
        miss = led[led["Evaluation_20d"] == "INACCURATE_NEEDS_POSTMORTEM"]

        if not pend.empty:
            ax_price.scatter(pend["dt"], pend["Close"], color="#2563eb", edgecolors="#ffffff", s=80, zorder=6, label=f"Live Pending ({len(pend)})")
        if not acc.empty:
            ax_price.scatter(acc["dt"], acc["Close"], color="#15803d", edgecolors="#ffffff", s=95, zorder=7, marker="^", label=f"Live Accurate ({len(acc)})")
        if not miss.empty:
            ax_price.scatter(miss["dt"], miss["Close"], color="#dc2626", s=95, zorder=8, marker="x", lw=2.2, label=f"Live Miss ({len(miss)})")

    patches = [
        mpatches.Patch(color="#bbf7d0", alpha=0.65, label="Solid UPTREND Campaign"),
        mpatches.Patch(color="#fecaca", alpha=0.65, label="Solid DOWNTREND Campaign"),
        mpatches.Patch(color="#fef08a", alpha=0.65, label="NEUTRAL Compression"),
    ]
    handles, _ = ax_price.get_legend_handles_labels()
    ax_price.legend(handles=handles + patches, loc="upper left", ncol=4, fontsize=8.4)
    ax_price.set_title(
        f"${ticker} v3 Solid Hysteresis Regime Campaigns — Active Champion: {champ_name}",
        fontsize=12, fontweight="bold",
    )
    ax_price.set_ylabel("Adjusted Close (USD)")
    ax_price.grid(True, alpha=0.25)

    ar = arena_df.iloc[::-1]
    y_ar = np.arange(len(ar))
    ar_cols = ["#2563eb" if f == champ_name else "#64748b" for f in ar["framework"]]
    bars = ax_arena.barh(y_ar, ar["profit_factor_1y"], color=ar_cols, alpha=0.88, height=0.52)
    ax_arena.axvline(1.0, color="#dc2626", ls="--", lw=1.0, label="Breakeven PF = 1.0")
    ax_arena.set_yticks(y_ar)
    ax_arena.set_yticklabels(
        [f"{r.framework}\n({r.avg_campaign_days_1y:.0f}d avg block)" for r in ar.itertuples()],
        fontsize=8.3,
    )
    ax_arena.set_xlim(0, max(float(ar["profit_factor_1y"].max()) * 1.54, 2.5))
    ax_arena.set_xlabel("Purged 1Y Out-of-Sample Profit Factor (Triple-Barrier ATR)")
    ax_arena.set_title("Framework Governor: Champion vs. Challengers", fontsize=11, fontweight="bold")
    ax_arena.grid(True, axis="x", alpha=0.25)

    for b, r in zip(bars, ar.itertuples()):
        tag = f" PF {r.profit_factor_1y:.2f} | EV {r.net_ev_1y_atr:+.2f} ATR"
        ax_arena.text(b.get_width() + 0.04, b.get_y() + b.get_height() / 2.0, tag, va="center", ha="left", fontsize=8.0, fontweight="bold")

    top_s = sig_df.head(8).iloc[::-1]
    y_s = np.arange(len(top_s))
    s_cols = [
        "#9ca3af" if st != "ACTIVE_DRIVER" else ("#0d9488" if grp.startswith("Cross") else "#4f46e5")
        for st, grp in zip(top_s["governor_status"], top_s["source_group"])
    ]
    ax_sig.barh(y_s, top_s["blended_ic"], color=s_cols, alpha=0.88, height=0.55)
    ax_sig.axvline(0.0, color="#374151", lw=0.9)
    ax_sig.set_yticks(y_s)
    ax_sig.set_yticklabels(top_s["feature"], fontsize=8.2)
    max_ic = max(float(top_s["blended_ic"].abs().max()) * 1.28, 0.12)
    ax_sig.set_xlim(-max_ic, max_ic)
    ax_sig.set_xlabel("Purged Out-of-Sample Spearman IC (Teal = Cross-Asset, Indigo = MU)")
    ax_sig.set_title("Signal Governor: Top Ranked Predictive Drivers", fontsize=11, fontweight="bold")
    ax_sig.grid(True, axis="x", alpha=0.25)

    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def save_historical_pivot_plot(
    base: pd.DataFrame,
    pivots: pd.DataFrame,
    sig_df: pd.DataFrame,
    out_path: Path,
    ticker: str = "MU",
) -> None:
    import matplotlib.pyplot as plt

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(13, 7.8), gridspec_kw={"height_ratios": [2.2, 1.0]}, constrained_layout=True
    )
    ax1.plot(base.index, base["Close"], color="#1f2937", lw=1.25, label=f"{ticker} Adj Close")
    if base["SMA200"].notna().any():
        ax1.plot(base.index, base["SMA200"], color="#2563eb", lw=1.1, ls="--", label="200-Day SMA")
    ax1.plot(base.index, base["Event_AVWAP"], color="#d97706", lw=1.0, alpha=0.85, label="Event-Anchored VWAP")

    tops = pivots[pivots["Is_Local_Top"]]
    bots = pivots[pivots["Is_Local_Bottom"]]
    ax1.scatter(tops.index, tops["Close"], color="#dc2626", marker="v", s=50, zorder=5, label="Historical Local Top")
    ax1.scatter(bots.index, bots["Close"], color="#16a34a", marker="^", s=50, zorder=5, label="Historical Local Bottom")
    ax1.set_yscale("log")
    ax1.set_title(f"${ticker} Multi-Cycle Price History & Pivots (Log Scale)", fontsize=12, fontweight="bold")
    ax1.set_ylabel("Adjusted Price (USD, log)")
    ax1.grid(True, alpha=0.25)
    ax1.legend(loc="upper left", ncol=4, fontsize=8.8)

    active_cnt = int((sig_df["governor_status"] == "ACTIVE_DRIVER").sum())
    muted_cnt = int((sig_df["governor_status"] != "ACTIVE_DRIVER").sum())
    top6 = sig_df.head(6).iloc[::-1]
    ax2.barh(top6["feature"], top6["blended_ic"].abs(), color="#2563eb", alpha=0.85, height=0.5)
    ax2.set_xlabel("|Blended Purged Spearman IC|")
    ax2.set_title(f"Signal Governor Pool Audit ({active_cnt} Active Drivers, {muted_cnt} Muted Decayed)", fontsize=11, fontweight="bold")
    ax2.grid(True, axis="x", alpha=0.25)

    fig.savefig(out_path, dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 8. CLI Entrypoint
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="v3.0 Self-Evolving $MU Multi-Model Regime & Three-Governor Engine."
    )
    parser.add_argument("--ticker", default="MU", help="Primary stock ticker (default: MU).")
    parser.add_argument(
        "--benchmark",
        default="SOXX",
        help="Primary benchmark ticker (kept for CLI backward compatibility with daily_mu_regime.yml).",
    )
    parser.add_argument(
        "--peers",
        default=",".join(DEFAULT_PEERS),
        help="Comma-separated cross-asset lead-lag tickers to fetch from Tiingo (default: SOXX,WDC,NVDA,HYG,IEF).",
    )
    parser.add_argument("--tiingo-key", default=os.environ.get("TIINGO_API_KEY", ""), help="Tiingo API key.")
    parser.add_argument("--gemini-key", default=os.environ.get("GEMINI_API_KEY", ""), help="Optional free Google AI Studio GEMINI_API_KEY.")
    parser.add_argument("--gemini-model", default=os.environ.get("GEMINI_MODEL", ""), help="Optional Gemini model override.")
    parser.add_argument("--start", default="2010-01-01", help="Start date YYYY-MM-DD for Tiingo pull.")
    parser.add_argument("--end", default=None, help="Optional end date YYYY-MM-DD.")
    parser.add_argument("--csv", default=None, help="Local OHLCV CSV path for primary ticker.")
    parser.add_argument("--benchmark-csv", default=None, help="Optional local CSV for SOXX benchmark.")
    parser.add_argument("--demo", action="store_true", help="Run offline multi-asset synthetic cycle verification.")
    parser.add_argument("--window", type=int, default=15, help="Fractal pivot window for historical pivot chart.")
    parser.add_argument("--min-swing", type=float, default=0.12, help="Minimum swing fraction for historical pivot chart.")
    parser.add_argument("--out-dir", default=None, help="Output directory for JSON, CSVs, charts, and Markdown report.")
    parser.add_argument("--plot", action="store_true", help="Render PNG charts into --out-dir.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    peers_data: Dict[str, pd.DataFrame] = {}

    if args.demo:
        print("[INFO] Running v3.0 offline verification on multi-asset lead-lag synthetic dataset...")
        mu_df, peers_data = generate_demo_multi_asset_data()
        source_label = "Multi-Asset Synthetic Demo"
    elif args.csv:
        mu_df = load_ohlcv_csv(args.csv)
        source_label = f"CSV ({args.csv})"
        if args.benchmark_csv:
            peers_data["SOXX"] = load_ohlcv_csv(args.benchmark_csv)
    elif args.tiingo_key:
        try:
            peers_data = live_prices(args)
        except ValueError as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 1
        mu_df = peers_data.pop(args.ticker.upper())
        source_label = f"Tiingo Multi-Asset ({args.ticker})"
    else:
        print("[ERROR] Provide --tiingo-key (or TIINGO_API_KEY), --csv, or --demo.", file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir or "./results")
    out_dir.mkdir(parents=True, exist_ok=True)
    gov_state_path = out_dir / "governor_state.json"

    incumbent_champ: Optional[str] = None
    if gov_state_path.exists():
        try:
            incumbent_champ = json.loads(gov_state_path.read_text()).get("champion_framework")
        except Exception:
            incumbent_champ = None

    base, X_feat, badges = build_feature_matrix(mu_df, peers_data)
    targets = compute_triple_barrier_targets(base, base["ATR14"])
    pivots = detect_local_pivots(mu_df, window=args.window, min_swing_pct=args.min_swing)

    sig_df = evaluate_signal_governor(X_feat, targets, as_of_idx=len(base) - 1)
    regimes_map, conv_map = run_competing_frameworks(base, X_feat, targets)
    arena_df, champion, gov_action = score_framework_arena(regimes_map, targets, incumbent_champ)

    champ_states = regimes_map[champion]
    champ_conv = float(conv_map[champion][-1])
    champ_row = arena_df.loc[arena_df["framework"] == champion].iloc[0]
    latest = base.iloc[-1]

    live_regime = champ_states[-1]
    tactical_note = "Hold Solid Campaign"
    if live_regime == "UPTREND" and badges["top_badges"]:
        tactical_note = f"TRIM_OR_HEDGE_ALERT ({', '.join(badges['top_badges'])})"
    elif live_regime == "DOWNTREND" and badges["bottom_badges"]:
        tactical_note = f"CAPITULATION_COVER_ALERT ({', '.join(badges['bottom_badges'])})"

    active_top_drivers = sig_df[sig_df["governor_status"] == "ACTIVE_DRIVER"].head(3)["feature"].tolist()
    scaled_score = int(np.clip(round(champ_conv * 5.0), -5, 5))

    regime_state: Dict[str, object] = {
        "as_of_date": str(base.index[-1].date()),
        "close": round(float(latest["Close"]), 2),
        "regime": live_regime,
        "champion_framework": champion,
        "campaign_day": int(champ_row["current_campaign_day"]),
        "conviction_score": round(champ_conv, 3),
        "trend_score": scaled_score,
        "rsi14": round(float(latest["RSI14"]), 1),
        "weekly_rsi14": round(float(latest["Weekly_RSI14"]), 1),
        "sma200_ext_pct": round(float(latest["SMA200_Ext"] * 100.0), 1) if pd.notna(latest["SMA200_Ext"]) else None,
        "adx14": round(float(latest["ADX14"]), 1) if pd.notna(latest["ADX14"]) else None,
        "tactical_sizing_note": tactical_note,
        "structure_drivers": [
            f"Champion: {champion} (Day {int(champ_row['current_campaign_day'])}, PF={champ_row['profit_factor_1y']:.2f})",
            f"Top Signals: {', '.join(active_top_drivers)}",
            f"Sizing: {tactical_note}",
        ],
        "active_top_warnings_5d": badges["top_badges"] if live_regime == "UPTREND" else [],
        "active_bottom_signals_5d": badges["bottom_badges"] if live_regime == "DOWNTREND" else [],
    }

    print(f"\n{'=' * 112}")
    print(f" $MU v3.0 THREE-GOVERNOR TOURNAMENT SUMMARY ({source_label} | As of {regime_state['as_of_date']})")
    print(f"{'=' * 112}")
    print(arena_df.to_string(index=False))
    print(f"\n[GOVERNOR 2 ACTION] {gov_action}")
    print(
        f"[LIVE CALL] {regime_state['regime']} (Day {regime_state['campaign_day']} of solid block) @ ${regime_state['close']} "
        f"| Conviction: {champ_conv:+.2f} | Sizing Note: {tactical_note}"
    )

    sig_df.to_csv(out_dir / "v3_signal_governor_rankings.csv", index=False)
    arena_df.to_csv(out_dir / "v3_framework_arena_standings.csv", index=False)
    sig_df.to_csv(out_dir / f"{args.ticker.lower()}_top_indicator_rankings.csv", index=False)
    arena_df.to_csv(out_dir / f"{args.ticker.lower()}_bottom_indicator_rankings.csv", index=False)
    pivot_events = pivots[pivots["Is_Local_Top"] | pivots["Is_Local_Bottom"]].copy()
    pivot_events["Pivot_Type"] = np.where(pivot_events["Is_Local_Top"], "LOCAL_TOP", "LOCAL_BOTTOM")
    pivot_events[["Close", "Pivot_Type"]].to_csv(out_dir / f"{args.ticker.lower()}_historical_pivots.csv")

    with open(out_dir / f"{args.ticker.lower()}_latest_regime.json", "w", encoding="utf-8") as f:
        json.dump(regime_state, f, indent=2)

    gov_payload = {
        "as_of_date": regime_state["as_of_date"],
        "champion_framework": champion,
        "governor_action": gov_action,
        "live_regime": live_regime,
        "campaign_day": int(champ_row["current_campaign_day"]),
        "active_feature_count": int((sig_df["governor_status"] == "ACTIVE_DRIVER").sum()),
        "muted_feature_count": int((sig_df["governor_status"] != "ACTIVE_DRIVER").sum()),
        "arena_standings": arena_df.to_dict(orient="records"),
    }
    gov_state_path.write_text(json.dumps(gov_payload, indent=2), encoding="utf-8")

    ledger_df = update_prediction_ledger(
        out_dir / f"{args.ticker.lower()}_prediction_ledger.csv", regime_state, base, targets
    )
    report_path = generate_daily_executive_report(
        out_dir, regime_state, arena_df, sig_df, gov_action,
        gemini_key=args.gemini_key, gemini_model=args.gemini_model or None,
    )
    print(f"[EXPORT] Generated daily executive report: {report_path}")

    if args.plot:
        save_historical_pivot_plot(
            base, pivots, sig_df, out_dir / f"{args.ticker.lower()}_pivot_backtest_chart.png", ticker=args.ticker
        )
        save_v3_scorecard_plot(
            base, champ_states, champion, arena_df, sig_df, ledger_df,
            out_dir / f"{args.ticker.lower()}_prediction_scorecard.png", ticker=args.ticker,
        )
        print("[EXPORT] Rendered mu_pivot_backtest_chart.png and v3 solid-zone mu_prediction_scorecard.png")

    source = "demo" if args.demo else "csv" if args.csv else "tiingo"
    append_prediction_log(out_dir / "model_prediction_log.csv", regime_state,
                          regimes_map, conv_map, args.ticker, source, mu_df, peers_data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
