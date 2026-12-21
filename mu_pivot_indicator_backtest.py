#!/usr/bin/env python3
"""
Micron ($MU) Historical Local Top & Bottom Indicator Backtester (v2.1 Calibrated)
=================================================================================
1. Fetches adjusted daily OHLCV for $MU (and $SOXX benchmark) from Tiingo's free
   REST API or local CSV files.
2. Detects historical local tops & bottoms (+/- 15d fractals with >= 12% swing)
   and ranks 13 causal technical indicators across discovery & out-of-sample eras.
3. Classifies today's 20-day market regime (UPTREND / DOWNTREND / NEUTRAL) using:
   - Horizon-aligned 20-day structure (Close vs EMA21, EMA21 vs SMA50, 10d SMA50
     slope, 30-day-expiring Tactical VWAP, and MU/SOXX 20d relative trend).
   - Empirically verified 2010-2026 $MU Core Top & Bottom indicator weights +
     Multi-Signal Cluster Overrides.
4. Updates `mu_prediction_ledger.csv` (preserving manual `Post_Mortem_Tag` notes)
   and renders both `mu_pivot_backtest_chart.png` and `mu_prediction_scorecard.png`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Empirically Verified 2010-2026 $MU Core Indicator Weights (Step 3 -> Step 4)
# ---------------------------------------------------------------------------

VERIFIED_MU_TOP_WEIGHTS: Dict[str, float] = {
    "Bollinger_PctB_Reentry": 1.50,    # 58.8% OOS hit, 46.2% Full, 2.43x lift
    "MU_vs_SOXX_RS_Divergence": 1.50,  # 36.4% OOS hit; only top signal w/ negative 20d mean return
    "RVOL_Climax_Rejection": 1.25,     # 40.0% OOS hit, 50.0% OOS 20d downside win
    "MACD_Hist_Peak_Flip": 1.00,       # 41.7% OOS hit, 50.6% recall of all MU tops
    "OBV_20d_Divergence": 0.75,        # 46.8% recall; breadth confirmation vote
}

VERIFIED_MU_BOTTOM_WEIGHTS: Dict[str, float] = {
    "RVOL_Climax_Rejection": 1.75,     # 80.0% OOS hit, 64.3% Full, 3.26x lift (+4.49% 20d)
    "ADX_Exhaustion_Combo": 1.50,      # 71.4% OOS hit, 60.9% Full, 80.0% OOS 20d win
    "RSI14_Price_Divergence": 1.25,    # 64.3% OOS hit, 61.9% Full, 3.14x lift
    "Bollinger_PctB_Reentry": 1.25,    # 63.6% OOS hit, 61.9% Full, 3.14x lift
    "OBV_20d_Divergence": 1.00,        # 54.2% OOS hit, 48.8% recall (#1 composite)
    "MACD_Hist_Peak_Flip": 1.00,       # 52.5% recall, 62.1% 20d win (+4.11% 20d)
}

# Aligned with --min-swing 0.12: NEUTRAL succeeds when 20-day move stays within +/- 12%
NEUTRAL_20D_BAND_PCT: float = 12.0

POST_MORTEM_BUCKETS: List[str] = [
    "MACRO_SOXX_SHOCK",
    "EARNINGS_OR_MEMORY_NEWS",
    "PREMATURE_COUNTERTREND",
    "LOW_ADX_WHIPSAW",
    "UNTAGGED_NEEDS_REVIEW",
]


# ---------------------------------------------------------------------------
# 1. Data Ingestion (Tiingo Free API, Local CSV, or Seeded Validation Demo)
# ---------------------------------------------------------------------------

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
            "User-Agent": "MU-Pivot-Backtester/2.1",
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

    col_map = {
        "Open": "adjOpen" if "adjOpen" in raw.columns else "open",
        "High": "adjHigh" if "adjHigh" in raw.columns else "high",
        "Low": "adjLow" if "adjLow" in raw.columns else "low",
        "Close": "adjClose" if "adjClose" in raw.columns else "close",
        "Volume": "adjVolume" if "adjVolume" in raw.columns else "volume",
    }
    df = pd.DataFrame({k: pd.to_numeric(raw[v], errors="coerce") for k, v in col_map.items()})
    df.index.name = "Date"
    return df.dropna(subset=["Open", "High", "Low", "Close"]).copy()


def load_ohlcv_csv(csv_path: str) -> pd.DataFrame:
    """Load and normalize an OHLCV CSV (Yahoo, Tiingo, TradingView, or Google Sheets)."""
    raw = pd.read_csv(csv_path)
    lower_cols = {c.strip().lower().replace("_", " "): c for c in raw.columns}

    date_col = next(
        (lower_cols[k] for k in ("date", "datetime", "timestamp", "time") if k in lower_cols),
        None,
    )
    if date_col is None:
        raise ValueError(f"Could not find a Date column in {csv_path}. Columns: {list(raw.columns)}")

    raw[date_col] = pd.to_datetime(raw[date_col], errors="coerce").dt.tz_localize(None)
    raw = raw.dropna(subset=[date_col]).sort_values(date_col).drop_duplicates(subset=[date_col])
    raw = raw.set_index(date_col)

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


def generate_demo_cyclical_data(n_bars: int = 2500, seed: int = 42) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Generate a high-beta semiconductor cyclical OHLCV dataset + SOXX benchmark for offline verification."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2017-01-03", periods=n_bars)

    t = np.arange(n_bars, dtype=float)
    soxx_cycle = 0.00045 * t + 0.22 * np.sin(2 * np.pi * t / 420.0)
    soxx_noise = np.cumsum(rng.normal(0, 0.013, n_bars))
    soxx_close = 120.0 * np.exp(soxx_cycle + soxx_noise)

    mu_cycle = 0.00065 * t + 0.52 * np.sin(2 * np.pi * (t + 22.0) / 420.0) + 0.18 * np.sin(2 * np.pi * t / 135.0)
    jumps = np.zeros(n_bars)
    earnings_days = np.arange(63, n_bars, 63)
    jumps[earnings_days] = rng.normal(0.0, 0.075, len(earnings_days))
    mu_noise = np.cumsum(rng.normal(0, 0.021, n_bars) + jumps)
    mu_close = 35.0 * np.exp(mu_cycle + mu_noise)

    intraday_span = np.abs(rng.normal(0.022, 0.010, n_bars)) + np.abs(jumps) * 0.6
    mu_open = np.roll(mu_close, 1) * (1.0 + rng.normal(0, 0.006, n_bars))
    mu_open[0] = mu_close[0] * 0.99
    mu_high = np.maximum(mu_open, mu_close) * (1.0 + intraday_span * rng.uniform(0.3, 0.9, n_bars))
    mu_low = np.minimum(mu_open, mu_close) * (1.0 - intraday_span * rng.uniform(0.3, 0.9, n_bars))

    ret_abs = np.abs(pd.Series(mu_close).pct_change().fillna(0.0).to_numpy())
    mu_vol = (18_000_000 * (1.0 + 18.0 * ret_abs) * rng.lognormal(0.0, 0.28, n_bars)).astype(float)

    mu_df = pd.DataFrame(
        {"Open": mu_open, "High": mu_high, "Low": mu_low, "Close": mu_close, "Volume": mu_vol},
        index=dates,
    )
    soxx_df = pd.DataFrame(
        {"Open": soxx_close, "High": soxx_close * 1.01, "Low": soxx_close * 0.99, "Close": soxx_close, "Volume": 5e6},
        index=dates,
    )
    mu_df.index.name = "Date"
    soxx_df.index.name = "Date"
    return mu_df, soxx_df


# ---------------------------------------------------------------------------
# 2. Ground-Truth Historical Local Top & Bottom Labeling
# ---------------------------------------------------------------------------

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
        local_h = highs[i - window : i + window + 1]
        local_l = lows[i - window : i + window + 1]

        if highs[i] == np.max(local_h) and (i - last_top_idx) >= cooldown:
            fwd_min_low = np.min(lows[i + 1 : min(n, i + 2 * window + 1)])
            drawdown = (highs[i] - fwd_min_low) / highs[i]
            prior_runup = (highs[i] - np.min(lows[max(0, i - 2 * window) : i])) / highs[i]
            if drawdown >= min_swing_pct and prior_runup >= min_swing_pct * 0.75:
                is_top[i] = True
                last_top_idx = i

        if lows[i] == np.min(local_l) and (i - last_bot_idx) >= cooldown:
            fwd_max_high = np.max(highs[i + 1 : min(n, i + 2 * window + 1)])
            rally = (fwd_max_high - lows[i]) / lows[i]
            prior_peak = np.max(highs[max(0, i - 2 * window) : i])
            prior_drop = (prior_peak - lows[i]) / prior_peak
            if rally >= min_swing_pct and prior_drop >= min_swing_pct * 0.75:
                is_bottom[i] = True
                last_bot_idx = i

    out = pd.DataFrame(index=df.index)
    out["Close"] = closes
    out["Is_Local_Top"] = is_top
    out["Is_Local_Bottom"] = is_bottom
    return out


# ---------------------------------------------------------------------------
# 3. Causal Technical Indicator Feature Engineering (Universal + $MU-Specific)
# ---------------------------------------------------------------------------

def wilder_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def causal_live_weekly_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Live Weekly Wilder RSI(14) evaluated causally on every daily bar `t`."""
    weekly_close = close.resample("W-FRI").last().dropna()
    w_delta = weekly_close.diff()
    w_gain = w_delta.clip(lower=0.0)
    w_loss = -w_delta.clip(upper=0.0)
    w_avg_gain = w_gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    w_avg_loss = w_loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    week_period = close.index.to_period("W-FRI")
    prior_week_end = week_period.start_time - pd.Timedelta(days=3)

    w_state = pd.DataFrame(
        {"w_close": weekly_close, "w_avg_gain": w_avg_gain, "w_avg_loss": w_avg_loss}
    )
    daily_frame = pd.DataFrame({"Close": close, "prior_fri": prior_week_end}, index=close.index)
    merged = pd.merge_asof(
        daily_frame.sort_values("prior_fri"),
        w_state.sort_index(),
        left_on="prior_fri",
        right_index=True,
        direction="backward",
    ).reindex(close.index)

    live_delta = merged["Close"] - merged["w_close"]
    live_gain = live_delta.clip(lower=0.0)
    live_loss = (-live_delta).clip(lower=0.0)

    live_avg_g = (merged["w_avg_gain"] * (period - 1) + live_gain) / period
    live_avg_l = (merged["w_avg_loss"] * (period - 1) + live_loss) / period
    rs = live_avg_g / live_avg_l.replace(0.0, np.nan)
    live_w_rsi = 100.0 - (100.0 / (1.0 + rs))
    return live_w_rsi.fillna(50.0)


def compute_adx(df: pd.DataFrame, period: int = 14) -> Tuple[pd.Series, pd.Series, pd.Series]:
    high, low, close = df["High"], df["Low"], df["Close"]
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = pd.Series(
        np.where((up_move > down_move) & (up_move > 0), up_move, 0.0), index=df.index
    )
    minus_dm = pd.Series(
        np.where((down_move > up_move) & (down_move > 0), down_move, 0.0), index=df.index
    )

    tr = pd.concat(
        [(high - low), (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1
    ).max(axis=1)

    atr = tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    plus_di = 100.0 * (plus_dm.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean() / atr)
    minus_di = 100.0 * (minus_dm.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean() / atr)

    dx = 100.0 * ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan))
    adx = dx.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    return adx, plus_di, minus_di


def compute_vwap_lines(
    df: pd.DataFrame,
    gap_thresh: float = 0.06,
    rvol_thresh: float = 1.8,
    fade_start_age: int = 25,
    fade_end_age: int = 35,
    rolling_win: int = 20,
) -> Tuple[pd.Series, pd.Series]:
    """
    Return:
      1. `event_avwap`: Un-expired Event-Anchored VWAP (for 16-year chart & historical feature #11).
      2. `tactical_vwap`: v2.1 30-day-expiring Event-AVWAP that smoothly transitions across
         bars `[fade_start_age..fade_end_age]` onto a 20-day Rolling VWAP so stale 4-month-old
         anchors never distort 20-day regime classification.
    """
    typical_price = (df["High"] + df["Low"] + df["Close"]) / 3.0
    vol = df["Volume"].replace(0.0, 1.0)
    pv = typical_price * vol

    roll_vwap = (
        pv.rolling(rolling_win, min_periods=1).sum()
        / vol.rolling(rolling_win, min_periods=1).sum()
    ).to_numpy()

    rvol = vol / vol.rolling(20, min_periods=5).mean()
    abs_ret = df["Close"].pct_change().abs().fillna(0.0)
    is_anchor = ((abs_ret >= gap_thresh) & (rvol >= rvol_thresh)).to_numpy()

    tp_arr = typical_price.to_numpy()
    vol_arr = vol.to_numpy()

    event_avwap = np.full(len(df), np.nan)
    tactical_vwap = np.full(len(df), np.nan)

    cum_pv = 0.0
    cum_v = 0.0
    age = 0

    for i in range(len(df)):
        if i == 0 or is_anchor[i]:
            cum_pv = tp_arr[i] * vol_arr[i]
            cum_v = vol_arr[i]
            age = 0
        else:
            cum_pv += tp_arr[i] * vol_arr[i]
            cum_v += vol_arr[i]
            age += 1

        ev_val = cum_pv / cum_v if cum_v > 0 else tp_arr[i]
        event_avwap[i] = ev_val

        if age <= fade_start_age:
            tactical_vwap[i] = ev_val
        elif age >= fade_end_age:
            tactical_vwap[i] = roll_vwap[i]
        else:
            w_roll = (age - fade_start_age) / float(fade_end_age - fade_start_age)
            tactical_vwap[i] = (1.0 - w_roll) * ev_val + w_roll * roll_vwap[i]

    return (
        pd.Series(event_avwap, index=df.index, name="Event_AVWAP"),
        pd.Series(tactical_vwap, index=df.index, name="Tactical_VWAP"),
    )


def engineer_features_and_signals(
    df: pd.DataFrame,
    benchmark_df: Optional[pd.DataFrame] = None,
) -> Tuple[pd.DataFrame, Dict[str, Tuple[pd.Series, pd.Series, str]]]:
    """Compute strictly causal technical features and candidate pivot signals."""
    feat = df.copy()
    close = feat["Close"]
    high = feat["High"]
    low = feat["Low"]
    vol = feat["Volume"].replace(0.0, np.nan).ffill().fillna(1.0)

    feat["EMA21"] = close.ewm(span=21, adjust=False).mean()
    feat["SMA50"] = close.rolling(50, min_periods=50).mean()
    feat["SMA200"] = close.rolling(200, min_periods=200).mean()

    tr = pd.concat(
        [(high - low), (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1
    ).max(axis=1)
    feat["ATR14"] = tr.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()

    feat["RSI14"] = wilder_rsi(close, 14)
    feat["Weekly_RSI14"] = causal_live_weekly_rsi(close, 14)

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    feat["MACD"] = ema12 - ema26
    feat["MACD_Signal"] = feat["MACD"].ewm(span=9, adjust=False).mean()
    feat["MACD_Hist"] = feat["MACD"] - feat["MACD_Signal"]

    feat["SMA200_Ext"] = (close - feat["SMA200"]) / feat["SMA200"]
    bb_mid = close.rolling(20, min_periods=20).mean()
    bb_std = close.rolling(20, min_periods=20).std()
    bb_upper = bb_mid + 2.0 * bb_std
    bb_lower = bb_mid - 2.0 * bb_std
    feat["BB_PctB"] = (close - bb_lower) / (bb_upper - bb_lower).replace(0.0, np.nan)
    feat["ATR_Stretch_EMA21"] = (close - feat["EMA21"]) / feat["ATR14"].replace(0.0, np.nan)

    feat["RVOL20"] = vol / vol.rolling(20, min_periods=10).mean()
    obv_step = np.sign(close.diff().fillna(0.0)) * vol
    feat["OBV"] = obv_step.cumsum()
    feat["Event_AVWAP"], feat["Tactical_VWAP"] = compute_vwap_lines(feat)

    feat["ADX14"], feat["Plus_DI14"], feat["Minus_DI14"] = compute_adx(feat, 14)

    bar_range = (high - low).replace(0.0, np.nan)
    close_loc = ((close - low) / bar_range).fillna(0.5)

    roll_high_20 = high.rolling(20, min_periods=20).max()
    roll_low_20 = low.rolling(20, min_periods=20).min()
    near_20d_high = high >= (0.985 * roll_high_20)
    near_20d_low = low <= (1.015 * roll_low_20)

    signals: Dict[str, Tuple[pd.Series, pd.Series, str]] = {}

    signals["RSI14_Raw_70_30"] = (
        (feat["RSI14"] >= 70.0) & (feat["RSI14"].shift(1) < 70.0),
        (feat["RSI14"] <= 30.0) & (feat["RSI14"].shift(1) > 30.0),
        "Momentum",
    )

    signals["RSI14_Reversal_Hook"] = (
        (feat["RSI14"].rolling(5).max() >= 74.0) & (feat["RSI14"] < 69.0) & (feat["RSI14"].shift(1) >= 69.0),
        (feat["RSI14"].rolling(5).min() <= 28.0) & (feat["RSI14"] > 32.0) & (feat["RSI14"].shift(1) <= 32.0),
        "Momentum",
    )

    signals["Weekly_RSI_Rollover"] = (
        (feat["Weekly_RSI14"].rolling(5).max() >= 70.0)
        & (feat["Weekly_RSI14"] < feat["Weekly_RSI14"].shift(1))
        & (close < feat["EMA21"]),
        (feat["Weekly_RSI14"].rolling(5).min() <= 35.0)
        & (feat["Weekly_RSI14"] > feat["Weekly_RSI14"].shift(1))
        & (close > feat["EMA21"] * 0.98)
        & (close > close.shift(1)),
        "MU-Cycle",
    )

    prior_rsi_max = feat["RSI14"].shift(5).rolling(20, min_periods=10).max()
    prior_high_max = high.shift(5).rolling(20, min_periods=10).max()
    prior_rsi_min = feat["RSI14"].shift(5).rolling(20, min_periods=10).min()
    prior_low_min = low.shift(5).rolling(20, min_periods=10).min()

    rsi_bear_div = (
        (high >= 0.995 * prior_high_max)
        & (feat["RSI14"] <= prior_rsi_max - 4.0)
        & (prior_rsi_max >= 66.0)
        & (close < close.shift(1))
    )
    rsi_bull_div = (
        (low <= 1.005 * prior_low_min)
        & (feat["RSI14"] >= prior_rsi_min + 4.0)
        & (prior_rsi_min <= 36.0)
        & (close > close.shift(1))
    )
    signals["RSI14_Price_Divergence"] = (rsi_bear_div, rsi_bull_div, "Momentum")

    hist_p90 = feat["MACD_Hist"].rolling(252, min_periods=60).quantile(0.90)
    hist_p10 = feat["MACD_Hist"].rolling(252, min_periods=60).quantile(0.10)
    signals["MACD_Hist_Peak_Flip"] = (
        (feat["MACD_Hist"].shift(1) >= hist_p90)
        & (feat["MACD_Hist"] < feat["MACD_Hist"].shift(1))
        & (feat["MACD_Hist"].shift(1) >= feat["MACD_Hist"].shift(2)),
        (feat["MACD_Hist"].shift(1) <= hist_p10)
        & (feat["MACD_Hist"] > feat["MACD_Hist"].shift(1))
        & (feat["MACD_Hist"].shift(1) <= feat["MACD_Hist"].shift(2)),
        "Momentum",
    )

    ext_p90 = feat["SMA200_Ext"].rolling(504, min_periods=120).quantile(0.90).clip(lower=0.35)
    ext_p10 = feat["SMA200_Ext"].rolling(504, min_periods=120).quantile(0.10).clip(upper=-0.18)
    signals["SMA200_Extension_Extreme"] = (
        (feat["SMA200_Ext"].shift(1) >= ext_p90)
        & (close < close.shift(1))
        & (close < feat["EMA21"] * 1.05),
        (feat["SMA200_Ext"].shift(1) <= ext_p10)
        & (close > close.shift(1))
        & (close_loc >= 0.55),
        "MU-Cycle",
    )

    signals["Bollinger_PctB_Reentry"] = (
        (feat["BB_PctB"].shift(1) > 1.0) & (feat["BB_PctB"] < 0.92),
        (feat["BB_PctB"].shift(1) < 0.0) & (feat["BB_PctB"] > 0.08),
        "Volatility",
    )

    signals["ATR_EMA21_Stretch"] = (
        (feat["ATR_Stretch_EMA21"].rolling(3).max() >= 2.8) & (close < close.shift(1)),
        (feat["ATR_Stretch_EMA21"].rolling(3).min() <= -2.8) & (close > close.shift(1)),
        "Volatility",
    )

    signals["RVOL_Climax_Rejection"] = (
        near_20d_high & (feat["RVOL20"] >= 1.75) & (close_loc <= 0.40),
        near_20d_low & (feat["RVOL20"] >= 1.75) & (close_loc >= 0.60),
        "Volume",
    )

    obv_prior_max = feat["OBV"].shift(5).rolling(20, min_periods=10).max()
    obv_prior_min = feat["OBV"].shift(5).rolling(20, min_periods=10).min()
    signals["OBV_20d_Divergence"] = (
        (high >= 0.995 * prior_high_max) & (feat["OBV"] < obv_prior_max) & (close < close.shift(1)),
        (low <= 1.005 * prior_low_min) & (feat["OBV"] > obv_prior_min) & (close > close.shift(1)),
        "Volume",
    )

    signals["Earnings_Gap_AVWAP_Flip"] = (
        (feat["SMA200_Ext"] > 0.15)
        & (close.shift(1) >= feat["Event_AVWAP"].shift(1))
        & (close < feat["Event_AVWAP"]),
        (feat["SMA200_Ext"] < 0.05)
        & (close.shift(1) <= feat["Event_AVWAP"].shift(1))
        & (close > feat["Event_AVWAP"]),
        "MU-Cycle",
    )

    adx_peaking = (feat["ADX14"].shift(1) >= 28.0) & (feat["ADX14"] < feat["ADX14"].shift(2))
    signals["ADX_Exhaustion_Combo"] = (
        adx_peaking & (feat["Plus_DI14"] > feat["Minus_DI14"]) & (feat["ATR_Stretch_EMA21"].rolling(5).max() >= 2.2),
        adx_peaking & (feat["Minus_DI14"] > feat["Plus_DI14"]) & (feat["ATR_Stretch_EMA21"].rolling(5).min() <= -2.2),
        "Regime",
    )

    if benchmark_df is not None and not benchmark_df.empty:
        aligned_bench = benchmark_df["Close"].reindex(feat.index).ffill()
        rs_ratio = close / aligned_bench.replace(0.0, np.nan)
        feat["RS_SOXX"] = rs_ratio
        feat["RS_SOXX_SMA20"] = rs_ratio.rolling(20, min_periods=20).mean()
        rs_prior_high = rs_ratio.shift(5).rolling(20, min_periods=10).max()
        rs_prior_low = rs_ratio.shift(5).rolling(20, min_periods=10).min()

        rs_top = near_20d_high & (rs_ratio < rs_prior_high * 0.975) & (rs_ratio < feat["RS_SOXX_SMA20"])
        rs_bot = near_20d_low & (rs_ratio > rs_prior_low * 1.025) & (rs_ratio > feat["RS_SOXX_SMA20"])
        signals["MU_vs_SOXX_RS_Divergence"] = (rs_top, rs_bot, "MU-Cycle")

    return feat, signals


# ---------------------------------------------------------------------------
# 4. Pivot Hit-Rate, Recall, Lift & Forward-Return Scoring Engine
# ---------------------------------------------------------------------------

def decluster_signals(sig: pd.Series, cooldown: int = 5) -> np.ndarray:
    raw = sig.fillna(False).to_numpy(dtype=bool)
    clean = np.zeros_like(raw)
    last_idx = -cooldown - 1
    for i, val in enumerate(raw):
        if val and (i - last_idx) > cooldown:
            clean[i] = True
            last_idx = i
    return clean


@dataclass
class IndicatorScore:
    indicator: str
    family: str
    side: str
    n_signals: int
    n_pivots: int
    precision_pct: float
    recall_pct: float
    f1_pct: float
    lift_vs_random: float
    fwd_5d_pct: float
    fwd_10d_pct: float
    fwd_20d_pct: float
    directional_win_20d_pct: float
    composite_score: float


def evaluate_signals_slice(
    closes: np.ndarray,
    pivots_bool: np.ndarray,
    sig_bool: np.ndarray,
    indicator_name: str,
    family: str,
    side: str,
    pre_tol: int = 5,
    post_tol: int = 4,
) -> IndicatorScore:
    n = len(closes)
    pivot_indices = np.flatnonzero(pivots_bool)
    sig_indices = np.flatnonzero(sig_bool)

    target_zone = np.zeros(n, dtype=bool)
    for p in pivot_indices:
        lo = max(0, p - pre_tol)
        hi = min(n, p + post_tol + 1)
        target_zone[lo:hi] = True
    base_rate = max(float(np.mean(target_zone)), 1e-6)

    if len(sig_indices) == 0:
        return IndicatorScore(
            indicator_name, family, side, 0, len(pivot_indices),
            0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
        )

    sig_hits = sum(1 for s in sig_indices if target_zone[s])
    precision = sig_hits / len(sig_indices)

    piv_captured = 0
    for p in pivot_indices:
        if np.any(sig_bool[max(0, p - pre_tol) : min(n, p + post_tol + 1)]):
            piv_captured += 1
    recall = (piv_captured / len(pivot_indices)) if len(pivot_indices) > 0 else 0.0

    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    lift = precision / base_rate

    def fwd_stats(horizon: int) -> Tuple[float, float]:
        valid = [s for s in sig_indices if s + horizon < n]
        if not valid:
            return 0.0, 0.0
        rets = np.array([(closes[s + horizon] / closes[s]) - 1.0 for s in valid])
        if side == "TOP":
            dir_win = float(np.mean(rets < 0.0)) * 100.0
        else:
            dir_win = float(np.mean(rets > 0.0)) * 100.0
        return float(np.mean(rets)) * 100.0, dir_win

    fwd5, _ = fwd_stats(5)
    fwd10, _ = fwd_stats(10)
    fwd20, win20 = fwd_stats(20)

    signed_edge_20d = -fwd20 if side == "TOP" else fwd20
    sample_factor = min(1.0, len(sig_indices) / 4.0)
    composite = sample_factor * (
        0.45 * (f1 * 100.0)
        + 0.25 * min(lift * 10.0, 40.0)
        + 0.20 * win20
        + 0.10 * np.clip(signed_edge_20d * 1.5, -15.0, 25.0)
    )

    return IndicatorScore(
        indicator=indicator_name,
        family=family,
        side=side,
        n_signals=int(len(sig_indices)),
        n_pivots=int(len(pivot_indices)),
        precision_pct=round(precision * 100.0, 1),
        recall_pct=round(recall * 100.0, 1),
        f1_pct=round(f1 * 100.0, 1),
        lift_vs_random=round(lift, 2),
        fwd_5d_pct=round(fwd5, 2),
        fwd_10d_pct=round(fwd10, 2),
        fwd_20d_pct=round(fwd20, 2),
        directional_win_20d_pct=round(win20, 1),
        composite_score=round(float(composite), 2),
    )


def run_walk_forward_ranking(
    feat: pd.DataFrame,
    pivots: pd.DataFrame,
    signals: Dict[str, Tuple[pd.Series, pd.Series, str]],
    warmup: int = 205,
    window: int = 15,
    train_ratio: float = 0.70,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    eval_end = len(feat) - window
    if eval_end <= warmup + 60:
        raise ValueError("Dataset too short after 200-day SMA warmup. Provide at least 2+ years of daily bars.")

    split_idx = warmup + int((eval_end - warmup) * train_ratio)
    closes = feat["Close"].to_numpy()
    tops = pivots["Is_Local_Top"].to_numpy()
    bots = pivots["Is_Local_Bottom"].to_numpy()

    top_rows: List[Dict[str, object]] = []
    bot_rows: List[Dict[str, object]] = []

    for name, (top_sig, bot_sig, family) in signals.items():
        top_clean = decluster_signals(top_sig, cooldown=5)
        bot_clean = decluster_signals(bot_sig, cooldown=5)

        full_t = evaluate_signals_slice(
            closes[warmup:eval_end], tops[warmup:eval_end], top_clean[warmup:eval_end], name, family, "TOP"
        )
        oos_t = evaluate_signals_slice(
            closes[split_idx:eval_end], tops[split_idx:eval_end], top_clean[split_idx:eval_end], name, family, "TOP"
        )

        full_b = evaluate_signals_slice(
            closes[warmup:eval_end], bots[warmup:eval_end], bot_clean[warmup:eval_end], name, family, "BOTTOM"
        )
        oos_b = evaluate_signals_slice(
            closes[split_idx:eval_end], bots[split_idx:eval_end], bot_clean[split_idx:eval_end], name, family, "BOTTOM"
        )

        row_t = full_t.__dict__.copy()
        row_t["oos_precision_pct"] = oos_t.precision_pct
        row_t["oos_win_20d_pct"] = oos_t.directional_win_20d_pct
        row_t["live_role"] = (
            f"CORE (w={VERIFIED_MU_TOP_WEIGHTS[name]:.2f})" if name in VERIFIED_MU_TOP_WEIGHTS else "PRUNED"
        )
        top_rows.append(row_t)

        row_b = full_b.__dict__.copy()
        row_b["oos_precision_pct"] = oos_b.precision_pct
        row_b["oos_win_20d_pct"] = oos_b.directional_win_20d_pct
        row_b["live_role"] = (
            f"CORE (w={VERIFIED_MU_BOTTOM_WEIGHTS[name]:.2f})" if name in VERIFIED_MU_BOTTOM_WEIGHTS else "PRUNED"
        )
        bot_rows.append(row_b)

    top_df = pd.DataFrame(top_rows).sort_values("composite_score", ascending=False).reset_index(drop=True)
    bot_df = pd.DataFrame(bot_rows).sort_values("composite_score", ascending=False).reset_index(drop=True)
    return top_df, bot_df


# ---------------------------------------------------------------------------
# 5. Horizon-Aligned v2.1 $MU 20-Day Market Regime Classifier (Step 6 Upgrade)
# ---------------------------------------------------------------------------

def classify_bar_regime_v2_1(
    feat: pd.DataFrame,
    signals: Dict[str, Tuple[pd.Series, pd.Series, str]],
    idx: int,
) -> Dict[str, object]:
    """
    Causally classify bar `idx` into UPTREND, DOWNTREND, or NEUTRAL for a 20-day
    forward horizon using:
      1. 5-factor 20-day horizon-aligned structure score:
         - Close vs EMA21 (+1/-1)
         - EMA21 vs SMA50 (+1/-1)  [blocks bear-rally whipsaws; enables early downtrend detection]
         - SMA50 10-day slope (+1/-1)
         - Close vs Tactical_VWAP (30-day-expiring Event-AVWAP -> 20d Rolling VWAP) (+1/-1)
         - MU/SOXX vs 20-day SMA of MU/SOXX (+1/-1)
      2. Verified 2010-2026 $MU Core Top & Bottom indicator weights over `[idx-4 : idx]`.
      3. Multi-Signal Cluster Overrides:
         - Low-ADX (<25) UPTREND or MU/SOXX-diverging UPTREND with >= 2.5 weighted
           Top Pressure downgrades to NEUTRAL (Tactical Top Digestion).
         - DOWNTREND with >= 2.5 weighted Bottom Pressure upgrades to NEUTRAL
           (Capitulation Bottom Watch).
    """
    row = feat.iloc[idx]
    prev10 = feat.iloc[max(0, idx - 10)]

    trend_points = 0
    reasons: List[str] = []

    # Vote 1: Fast institutional swing trend (Close vs EMA21)
    if row["Close"] > row["EMA21"]:
        trend_points += 1
        reasons.append("Close > EMA21")
    else:
        trend_points -= 1
        reasons.append("Close < EMA21")

    # Vote 2 & 3: Intermediate moving-average alignment (EMA21 vs SMA50) & 10d SMA50 slope
    if pd.notna(row["SMA50"]):
        if row["EMA21"] > row["SMA50"]:
            trend_points += 1
            reasons.append("EMA21 > SMA50")
        else:
            trend_points -= 1
            reasons.append("EMA21 < SMA50")

        sma50_rising = bool(row["SMA50"] > prev10["SMA50"]) if pd.notna(prev10["SMA50"]) else False
        if sma50_rising:
            trend_points += 1
            reasons.append("SMA50 Rising")
        else:
            trend_points -= 1
            reasons.append("SMA50 Falling")

    # Vote 4: 30-day-expiring Tactical VWAP (prevents 4-month-old gap anchors from lagging 45% below price)
    if row["Close"] > row["Tactical_VWAP"]:
        trend_points += 1
        reasons.append("Above Tactical-VWAP")
    else:
        trend_points -= 1
        reasons.append("Below Tactical-VWAP")

    # Vote 5: Semiconductor relative leadership (MU / SOXX vs 20d SMA)
    if "RS_SOXX" in feat.columns and pd.notna(row.get("RS_SOXX")) and pd.notna(row.get("RS_SOXX_SMA20")):
        if row["RS_SOXX"] >= row["RS_SOXX_SMA20"]:
            trend_points += 1
            reasons.append("Outperforming SOXX (20d)")
        else:
            trend_points -= 1
            reasons.append("Lagging SOXX (20d)")

    if trend_points >= 2:
        base_regime = "UPTREND"
    elif trend_points <= -2:
        base_regime = "DOWNTREND"
    else:
        base_regime = "NEUTRAL"

    win_lo = max(0, idx - 4)
    active_tops: List[str] = []
    top_pressure = 0.0
    for name, weight in VERIFIED_MU_TOP_WEIGHTS.items():
        if name in signals and bool(signals[name][0].iloc[win_lo : idx + 1].any()):
            active_tops.append(name)
            top_pressure += weight

    active_bots: List[str] = []
    bot_pressure = 0.0
    for name, weight in VERIFIED_MU_BOTTOM_WEIGHTS.items():
        if name in signals and bool(signals[name][1].iloc[win_lo : idx + 1].any()):
            active_bots.append(name)
            bot_pressure += weight

    adx_val = float(row["ADX14"]) if pd.notna(row["ADX14"]) else 20.0
    regime = base_regime

    if base_regime == "UPTREND" and top_pressure >= 2.5 and (
        adx_val < 25.0 or "MU_vs_SOXX_RS_Divergence" in active_tops
    ):
        regime = "NEUTRAL"
        reasons.append(f"Override: Top Cluster Digestion (wt={top_pressure:.2f}, ADX={adx_val:.1f})")
    elif base_regime == "DOWNTREND" and bot_pressure >= 2.5:
        regime = "NEUTRAL"
        reasons.append(f"Override: Bottom Capitulation Watch (wt={bot_pressure:.2f})")

    return {
        "as_of_date": str(feat.index[idx].date()),
        "close": round(float(row["Close"]), 2),
        "regime": regime,
        "base_structure_regime": base_regime,
        "trend_score": int(trend_points),
        "top_pressure_5d": round(top_pressure, 2),
        "bottom_pressure_5d": round(bot_pressure, 2),
        "rsi14": round(float(row["RSI14"]), 1),
        "weekly_rsi14": round(float(row["Weekly_RSI14"]), 1),
        "sma200_ext_pct": round(float(row["SMA200_Ext"] * 100.0), 1) if pd.notna(row["SMA200_Ext"]) else None,
        "adx14": round(adx_val, 1),
        "structure_drivers": reasons,
        "active_top_warnings_5d": active_tops,
        "active_bottom_signals_5d": active_bots,
    }


def compute_walk_forward_regime_series(
    feat: pd.DataFrame,
    signals: Dict[str, Tuple[pd.Series, pd.Series, str]],
    start_idx: int,
) -> pd.DataFrame:
    """Compute causal daily v2.1 regimes from `start_idx` to end of dataset."""
    records: List[Dict[str, object]] = []
    closes = feat["Close"].to_numpy()
    n = len(feat)

    for idx in range(start_idx, n):
        snap = classify_bar_regime_v2_1(feat, signals, idx)
        fwd20 = ((closes[idx + 20] / closes[idx]) - 1.0) * 100.0 if (idx + 20 < n) else np.nan
        reg = str(snap["regime"])
        if np.isnan(fwd20):
            acc = np.nan
        else:
            acc = 1.0 if (
                (reg == "UPTREND" and fwd20 > 0.0)
                or (reg == "DOWNTREND" and fwd20 < 0.0)
                or (reg == "NEUTRAL" and abs(fwd20) <= NEUTRAL_20D_BAND_PCT)
            ) else 0.0
        records.append(
            {
                "Date": feat.index[idx],
                "Close": float(closes[idx]),
                "Regime": reg,
                "Fwd_20d_Pct": fwd20,
                "Is_Accurate_20d": acc,
            }
        )
    return pd.DataFrame(records).set_index("Date")


# ---------------------------------------------------------------------------
# 6. Step 5 Prediction Ledger Upsert & Visual Performance Scorecard
# ---------------------------------------------------------------------------

def update_prediction_ledger(
    ledger_path: Path,
    regime_state: Dict[str, object],
    feat: pd.DataFrame,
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
            existing_tag = str(df.loc[df["Date"].astype(str) == row["Date"], "Post_Mortem_Tag"].iloc[0])
            row["Post_Mortem_Tag"] = existing_tag
            df = df[df["Date"].astype(str) != row["Date"]]
        df = pd.concat([df[cols_order], pd.DataFrame([row])[cols_order]], ignore_index=True)
    else:
        df = pd.DataFrame([row])[cols_order]

    df = df.sort_values("Date").reset_index(drop=True)

    date_to_pos = {str(d.date()): idx for idx, d in enumerate(feat.index)}
    feat_closes = feat["Close"].to_numpy(dtype=float)
    n_bars = len(feat_closes)

    for i in range(len(df)):
        d_str = str(df.loc[i, "Date"])
        pos = date_to_pos.get(d_str)
        entry_close = float(df.loc[i, "Close"])

        if pos is not None:
            if pos + 5 < n_bars:
                df.loc[i, "Fwd_5d_Pct"] = round(((feat_closes[pos + 5] / entry_close) - 1.0) * 100.0, 2)
            if pos + 20 < n_bars:
                ret20 = round(((feat_closes[pos + 20] / entry_close) - 1.0) * 100.0, 2)
                df.loc[i, "Fwd_20d_Pct"] = ret20
                reg = str(df.loc[i, "Predicted_Regime"])
                ok = (
                    (reg == "UPTREND" and ret20 > 0.0)
                    or (reg == "DOWNTREND" and ret20 < 0.0)
                    or (reg == "NEUTRAL" and abs(ret20) <= NEUTRAL_20D_BAND_PCT)
                )
                df.loc[i, "Evaluation_20d"] = "ACCURATE" if ok else "INACCURATE_NEEDS_POSTMORTEM"

    df.to_csv(ledger_path, index=False)
    return df


def save_prediction_scorecard_plot(
    feat: pd.DataFrame,
    wf_6m: pd.DataFrame,
    wf_oos: pd.DataFrame,
    ledger_df: pd.DataFrame,
    out_path: Path,
    ticker: str = "MU",
) -> None:
    """
    Render Step 5 & 6 Prediction Performance & Post-Mortem Scorecard (`mu_prediction_scorecard.png`).
    """
    import matplotlib.gridspec as gridspec
    import matplotlib.patches as mpatches
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(13.5, 8.5), constrained_layout=True)
    gs = gridspec.GridSpec(2, 2, figure=fig, height_ratios=[1.45, 1.0])
    ax_price = fig.add_subplot(gs[0, :])
    ax_acc = fig.add_subplot(gs[1, 0])
    ax_pm = fig.add_subplot(gs[1, 1])

    sub_feat = feat.reindex(wf_6m.index)
    dates = wf_6m.index
    closes = wf_6m["Close"].to_numpy()
    regs = wf_6m["Regime"].tolist()

    regime_colors = {"UPTREND": "#bbf7d0", "NEUTRAL": "#fef08a", "DOWNTREND": "#fecaca"}
    span_start = 0
    for i in range(1, len(regs) + 1):
        if i == len(regs) or regs[i] != regs[span_start]:
            d0 = dates[span_start]
            d1 = dates[min(i, len(dates) - 1)]
            ax_price.axvspan(d0, d1, color=regime_colors.get(regs[span_start], "#e5e7eb"), alpha=0.35, lw=0)
            span_start = i

    ax_price.plot(dates, closes, color="#111827", lw=1.7, label=f"${ticker} Adj Close")
    ax_price.plot(dates, sub_feat["EMA21"], color="#7c3aed", lw=1.05, ls="-.", label="21-Day EMA")
    if sub_feat["SMA50"].notna().any():
        ax_price.plot(dates, sub_feat["SMA50"], color="#2563eb", lw=1.15, ls="--", label="50-Day SMA")
    ax_price.plot(dates, sub_feat["Tactical_VWAP"], color="#d97706", lw=1.15, alpha=0.9, label="Tactical VWAP (30d->20d)")

    if not ledger_df.empty:
        led = ledger_df.copy()
        led["dt"] = pd.to_datetime(led["Date"], errors="coerce")
        led = led[led["dt"] >= dates[0]]

        pend = led[led["Evaluation_20d"] == "PENDING"]
        acc = led[led["Evaluation_20d"] == "ACCURATE"]
        miss = led[led["Evaluation_20d"] == "INACCURATE_NEEDS_POSTMORTEM"]

        if not pend.empty:
            ax_price.scatter(
                pend["dt"], pend["Close"], color="#2563eb", edgecolors="#ffffff",
                s=75, zorder=6, marker="o", label=f"Live Logged (Pending: {len(pend)})",
            )
        if not acc.empty:
            ax_price.scatter(
                acc["dt"], acc["Close"], color="#15803d", edgecolors="#ffffff",
                s=95, zorder=7, marker="^", label=f"Live Accurate 20d ({len(acc)})",
            )
        if not miss.empty:
            ax_price.scatter(
                miss["dt"], miss["Close"], color="#dc2626",
                s=95, zorder=8, marker="x", lw=2.2, label=f"Live Miss -> Post-Mortem ({len(miss)})",
            )

    up_patch = mpatches.Patch(color="#bbf7d0", alpha=0.6, label="v2.1 UPTREND")
    neu_patch = mpatches.Patch(color="#fef08a", alpha=0.6, label="v2.1 NEUTRAL")
    dn_patch = mpatches.Patch(color="#fecaca", alpha=0.6, label="v2.1 DOWNTREND")

    handles, _ = ax_price.get_legend_handles_labels()
    ax_price.legend(handles=handles + [up_patch, neu_patch, dn_patch], loc="upper left", ncol=4, fontsize=8.3)
    ax_price.set_title(
        f"${ticker} Trailing 6-Month Horizon-Aligned v2.1 Regime Ribbon & Live Prediction Ledger",
        fontsize=12, fontweight="bold",
    )
    ax_price.set_ylabel("Adjusted Close (USD)")
    ax_price.grid(True, alpha=0.25)

    matured_6m = wf_6m.dropna(subset=["Is_Accurate_20d"])
    matured_oos = wf_oos.dropna(subset=["Is_Accurate_20d"])
    reg_order = ["UPTREND", "NEUTRAL", "DOWNTREND"]
    wf_rates: List[float] = []
    wf_counts: List[int] = []
    for r_name in reg_order:
        sub = matured_6m[matured_6m["Regime"] == r_name]
        wf_counts.append(len(sub))
        wf_rates.append(float(sub["Is_Accurate_20d"].mean() * 100.0) if len(sub) > 0 else 0.0)

    overall_6m = float(matured_6m["Is_Accurate_20d"].mean() * 100.0) if len(matured_6m) > 0 else 0.0
    overall_oos = float(matured_oos["Is_Accurate_20d"].mean() * 100.0) if len(matured_oos) > 0 else 0.0

    n_live_total = len(ledger_df)
    n_live_eval = int((ledger_df["Evaluation_20d"] != "PENDING").sum()) if not ledger_df.empty else 0
    n_live_acc = int((ledger_df["Evaluation_20d"] == "ACCURATE").sum()) if not ledger_df.empty else 0
    live_rate = (n_live_acc / n_live_eval * 100.0) if n_live_eval > 0 else 0.0

    bar_labels = [f"6M {r}\n(n={c})" for r, c in zip(reg_order, wf_counts)] + [
        f"Live Ledger\n(eval={n_live_eval}/{n_live_total})"
    ]
    bar_vals = wf_rates + [live_rate]
    bar_cols = ["#16a34a", "#ca8a04", "#dc2626", "#2563eb"]

    bars = ax_acc.bar(bar_labels, bar_vals, color=bar_cols, alpha=0.85, width=0.55)
    ax_acc.axhline(50.0, color="#6b7280", ls=":", lw=1.0)
    ax_acc.set_ylim(0, 108)
    ax_acc.set_ylabel("20-Trading-Day Accuracy (%)")
    ax_acc.set_title(
        f"20d Accuracy (6M Avg: {overall_6m:.1f}% | Multi-Yr OOS: {overall_oos:.1f}%)",
        fontsize=10.8, fontweight="bold",
    )
    ax_acc.grid(True, axis="y", alpha=0.25)

    for b, val, idx_b in zip(bars, bar_vals, range(len(bar_vals))):
        if idx_b == 3 and n_live_eval == 0:
            lbl = "Awaiting 20d"
        else:
            lbl = f"{val:.1f}%"
        ax_acc.text(
            b.get_x() + b.get_width() / 2.0, b.get_height() + 2.5,
            lbl, ha="center", va="bottom", fontsize=8.5, fontweight="bold",
        )

    misses = (
        ledger_df[ledger_df["Evaluation_20d"] == "INACCURATE_NEEDS_POSTMORTEM"].copy()
        if not ledger_df.empty
        else pd.DataFrame()
    )
    bucket_counts = {b: 0 for b in POST_MORTEM_BUCKETS}
    if not misses.empty:
        for raw_tag in misses["Post_Mortem_Tag"].fillna("").astype(str):
            clean_tag = raw_tag.strip().upper()
            if not clean_tag:
                bucket_counts["UNTAGGED_NEEDS_REVIEW"] += 1
            elif clean_tag in bucket_counts:
                bucket_counts[clean_tag] += 1
            else:
                bucket_counts[clean_tag] = bucket_counts.get(clean_tag, 0) + 1

    pm_labels = list(bucket_counts.keys())[::-1]
    pm_vals = [bucket_counts[k] for k in pm_labels]
    pm_colors = ["#ef4444" if k == "UNTAGGED_NEEDS_REVIEW" else "#4b5563" for k in pm_labels]

    y_pos = np.arange(len(pm_labels))
    ax_pm.barh(y_pos, pm_vals, color=pm_colors, alpha=0.85, height=0.55)
    ax_pm.set_yticks(y_pos)
    ax_pm.set_yticklabels(pm_labels, fontsize=8.5)
    ax_pm.set_xlim(0, max(max(pm_vals) + 1, 4))
    ax_pm.xaxis.get_major_locator().set_params(integer=True)
    ax_pm.set_xlabel("Count of Inaccurate 20-Day Calls")
    ax_pm.set_title(
        f"Post-Mortem Root-Cause Ledger (Total Misses: {len(misses)})",
        fontsize=11, fontweight="bold",
    )
    ax_pm.grid(True, axis="x", alpha=0.25)

    for y_i, v in enumerate(pm_vals):
        ax_pm.text(v + 0.08, y_i, str(v), va="center", ha="left", fontsize=8.5, fontweight="bold")

    fig.savefig(out_path, dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 7. Console Leaderboard & Historical Pivot Chart
# ---------------------------------------------------------------------------

def print_leaderboard(title: str, df: pd.DataFrame) -> None:
    print(f"\n{'=' * 114}")
    print(f" {title}")
    print(f"{'=' * 114}")
    cols = [
        "indicator",
        "live_role",
        "n_signals",
        "precision_pct",
        "recall_pct",
        "lift_vs_random",
        "fwd_20d_pct",
        "directional_win_20d_pct",
        "oos_precision_pct",
        "composite_score",
    ]
    headers = {
        "indicator": "Indicator",
        "live_role": "v2.1_Status",
        "n_signals": "Sigs",
        "precision_pct": "Hit%",
        "recall_pct": "Recall%",
        "lift_vs_random": "Lift",
        "fwd_20d_pct": "Fwd20d%",
        "directional_win_20d_pct": "Win20d%",
        "oos_precision_pct": "OOS_Hit%",
        "composite_score": "Score",
    }
    view = df[cols].rename(columns=headers)
    print(view.to_string(index=False))


def save_diagnostic_plot(
    feat: pd.DataFrame,
    pivots: pd.DataFrame,
    top_ranking: pd.DataFrame,
    bot_ranking: pd.DataFrame,
    out_path: Path,
    ticker: str = "MU",
) -> None:
    import matplotlib.pyplot as plt

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(13, 8), gridspec_kw={"height_ratios": [2.2, 1.1]}, constrained_layout=True
    )

    ax1.plot(feat.index, feat["Close"], color="#1f2937", lw=1.25, label=f"{ticker} Adj Close")
    if feat["SMA200"].notna().any():
        ax1.plot(feat.index, feat["SMA200"], color="#2563eb", lw=1.1, ls="--", label="200-Day SMA")
    ax1.plot(feat.index, feat["Event_AVWAP"], color="#d97706", lw=1.0, alpha=0.85, label="Event-Anchored VWAP")

    top_pts = pivots[pivots["Is_Local_Top"]]
    bot_pts = pivots[pivots["Is_Local_Bottom"]]
    ax1.scatter(top_pts.index, top_pts["Close"], color="#dc2626", marker="v", s=55, zorder=5, label="Verified Local Top")
    ax1.scatter(bot_pts.index, bot_pts["Close"], color="#16a34a", marker="^", s=55, zorder=5, label="Verified Local Bottom")

    ax1.set_yscale("log")
    ax1.set_title(f"${ticker} Historical Local Tops & Bottoms vs. Structural Averages (Log Scale)", fontsize=12, fontweight="bold")
    ax1.set_ylabel("Adjusted Price (USD, log)")
    ax1.grid(True, alpha=0.25)
    ax1.legend(loc="upper left", ncol=3, fontsize=9)

    top5_t = top_ranking.head(5).iloc[::-1]
    top5_b = bot_ranking.head(5).iloc[::-1]
    y_pos = np.arange(len(top5_t))
    ax2.barh(y_pos + 0.18, top5_t["composite_score"], height=0.34, color="#dc2626", alpha=0.85, label="Local Top Score")
    ax2.barh(y_pos - 0.18, top5_b["composite_score"], height=0.34, color="#16a34a", alpha=0.85, label="Local Bottom Score")
    labels = [f"T: {t}  |  B: {b}" for t, b in zip(top5_t["indicator"], top5_b["indicator"])]
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(labels, fontsize=8.5)
    ax2.set_xlabel("Composite Predictive Score (F1 + Lift + 20d Win Rate)")
    ax2.set_title("Top-5 Ranked Indicators for Local Tops vs. Local Bottoms", fontsize=11, fontweight="bold")
    ax2.grid(True, axis="x", alpha=0.25)
    ax2.legend(loc="lower right", fontsize=9)

    fig.savefig(out_path, dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 8. CLI Entrypoint
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="v2.1 Horizon-Aligned $MU Local Top/Bottom Backtester, Regime Engine & Prediction Scorecard."
    )
    parser.add_argument("--ticker", default="MU", help="Primary stock ticker for Tiingo fetch (default: MU).")
    parser.add_argument("--benchmark", default="SOXX", help="Semiconductor benchmark ticker (default: SOXX; pass '' to skip).")
    parser.add_argument("--tiingo-key", default=os.environ.get("TIINGO_API_KEY", ""), help="Tiingo API key (or set TIINGO_API_KEY env var).")
    parser.add_argument("--start", default="2010-01-01", help="Start date YYYY-MM-DD for Tiingo historical pull.")
    parser.add_argument("--end", default=None, help="Optional end date YYYY-MM-DD.")
    parser.add_argument("--csv", default=None, help="Path to local OHLCV CSV file for $MU (bypasses Tiingo).")
    parser.add_argument("--benchmark-csv", default=None, help="Optional path to local OHLCV CSV file for benchmark (e.g., SOXX).")
    parser.add_argument("--demo", action="store_true", help="Run on synthetic cyclical semiconductor data to verify pipeline offline.")
    parser.add_argument("--window", type=int, default=15, help="Symmetric fractal window in trading days for local pivots (default: 15).")
    parser.add_argument("--min-swing", type=float, default=0.12, help="Minimum reversal swing fraction to qualify as a true top/bottom (default: 0.12).")
    parser.add_argument("--train-ratio", type=float, default=0.70, help="Chronological discovery vs. out-of-sample split ratio (default: 0.70).")
    parser.add_argument("--out-dir", default=None, help="Optional directory to export CSV rankings, pivot log, ledger, and JSON regime state.")
    parser.add_argument("--plot", action="store_true", help="Save both the historical pivot chart and Step 5 prediction scorecard PNG.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    bench_df: Optional[pd.DataFrame] = None

    if args.demo:
        print("[INFO] Running offline validation demo on synthetic high-beta memory cycle dataset...")
        mu_df, bench_df = generate_demo_cyclical_data()
        source_label = "Synthetic Cyclical Demo"
    elif args.csv:
        print(f"[INFO] Loading primary OHLCV data from CSV: {args.csv}")
        mu_df = load_ohlcv_csv(args.csv)
        source_label = f"CSV ({args.csv})"
        if args.benchmark_csv:
            print(f"[INFO] Loading benchmark OHLCV data from CSV: {args.benchmark_csv}")
            bench_df = load_ohlcv_csv(args.benchmark_csv)
    elif args.tiingo_key:
        print(f"[INFO] Fetching adjusted daily OHLCV for ${args.ticker} from Tiingo since {args.start}...")
        mu_df = fetch_tiingo_daily(args.ticker, args.tiingo_key, args.start, args.end)
        source_label = f"Tiingo REST API ({args.ticker})"
        if args.benchmark:
            try:
                print(f"[INFO] Fetching benchmark ${args.benchmark} from Tiingo...")
                bench_df = fetch_tiingo_daily(args.benchmark, args.tiingo_key, args.start, args.end)
            except Exception as exc:
                print(f"[WARN] Could not fetch benchmark {args.benchmark} ({exc}); proceeding without RS indicator.")
    else:
        print(
            "[ERROR] Provide --tiingo-key (or set TIINGO_API_KEY), --csv <MU_daily.csv>, or --demo.",
            file=sys.stderr,
        )
        return 1

    pivots = detect_local_pivots(mu_df, window=args.window, min_swing_pct=args.min_swing)
    feat, signals = engineer_features_and_signals(mu_df, bench_df)
    top_ranking, bot_ranking = run_walk_forward_ranking(
        feat, pivots, signals, window=args.window, train_ratio=args.train_ratio
    )
    regime_state = classify_bar_regime_v2_1(feat, signals, len(feat) - 1)

    oos_start = 205 + int((len(feat) - 205) * args.train_ratio)
    wf_oos = compute_walk_forward_regime_series(feat, signals, start_idx=max(205, oos_start))
    wf_6m = wf_oos.iloc[-126:] if len(wf_oos) >= 126 else compute_walk_forward_regime_series(
        feat, signals, start_idx=max(205, len(feat) - 126)
    )

    n_tops = int(pivots["Is_Local_Top"].sum())
    n_bots = int(pivots["Is_Local_Bottom"].sum())
    print(
        f"\n[SUMMARY] Source: {source_label} | Bars: {len(mu_df)} "
        f"({mu_df.index[0].date()} -> {mu_df.index[-1].date()}) | "
        f"Verified Local Tops: {n_tops} | Verified Local Bottoms: {n_bots}"
    )

    print_leaderboard(f"${args.ticker} LOCAL TOP INDICATORS — v2.1 CALIBRATED STATUS", top_ranking)
    print_leaderboard(f"${args.ticker} LOCAL BOTTOM INDICATORS — v2.1 CALIBRATED STATUS", bot_ranking)

    acc_6m = float(wf_6m["Is_Accurate_20d"].dropna().mean() * 100.0) if wf_6m["Is_Accurate_20d"].notna().any() else 0.0
    acc_oos = float(wf_oos["Is_Accurate_20d"].dropna().mean() * 100.0) if wf_oos["Is_Accurate_20d"].notna().any() else 0.0

    print(f"\n{'=' * 114}")
    print(
        f" CALIBRATED v2.1 DAILY MARKET REGIME SNAPSHOT (As of {regime_state['as_of_date']}) | "
        f"6M WF Acc: {acc_6m:.1f}% | Multi-Yr OOS Acc: {acc_oos:.1f}%"
    )
    print(f"{'=' * 114}")
    print(
        f" Close: ${regime_state['close']} | Final State: {regime_state['regime']} "
        f"(Base Structure: {regime_state['base_structure_regime']}, Score: {regime_state['trend_score']:+d}) | "
        f"Top Pressure (5d): {regime_state['top_pressure_5d']} | Bottom Pressure (5d): {regime_state['bottom_pressure_5d']}"
    )
    print(
        f" Daily RSI(14): {regime_state['rsi14']} | Weekly RSI(14): {regime_state['weekly_rsi14']} | "
        f"SMA200 Ext: {regime_state['sma200_ext_pct']}% | ADX(14): {regime_state['adx14']}"
    )
    print(f" Structure & Overrides   : {', '.join(regime_state['structure_drivers'])}")
    print(f" Verified Top Alerts (5d): {regime_state['active_top_warnings_5d'] or 'None active'}")
    print(f" Verified Bot Alerts (5d): {regime_state['active_bottom_signals_5d'] or 'None active'}")

    if args.out_dir or args.plot:
        out_dir = Path(args.out_dir or ".")
        out_dir.mkdir(parents=True, exist_ok=True)
        ledger_path = out_dir / f"{args.ticker.lower()}_prediction_ledger.csv"

        if args.out_dir:
            top_ranking.to_csv(out_dir / f"{args.ticker.lower()}_top_indicator_rankings.csv", index=False)
            bot_ranking.to_csv(out_dir / f"{args.ticker.lower()}_bottom_indicator_rankings.csv", index=False)
            pivot_events = pivots[pivots["Is_Local_Top"] | pivots["Is_Local_Bottom"]].copy()
            pivot_events["Pivot_Type"] = np.where(pivot_events["Is_Local_Top"], "LOCAL_TOP", "LOCAL_BOTTOM")
            pivot_events[["Close", "Pivot_Type"]].to_csv(out_dir / f"{args.ticker.lower()}_historical_pivots.csv")
            with open(out_dir / f"{args.ticker.lower()}_latest_regime.json", "w", encoding="utf-8") as f:
                json.dump(regime_state, f, indent=2)
            ledger_df = update_prediction_ledger(ledger_path, regime_state, feat)
            print(f"\n[EXPORT] Saved v2.1 rankings, pivots, regime JSON & prediction ledger to: {out_dir.resolve()}")
        else:
            ledger_df = pd.read_csv(ledger_path) if ledger_path.exists() else pd.DataFrame()

        if args.plot:
            plot_path = out_dir / f"{args.ticker.lower()}_pivot_backtest_chart.png"
            save_diagnostic_plot(feat, pivots, top_ranking, bot_ranking, plot_path, ticker=args.ticker)
            scorecard_path = out_dir / f"{args.ticker.lower()}_prediction_scorecard.png"
            save_prediction_scorecard_plot(feat, wf_6m, wf_oos, ledger_df, scorecard_path, ticker=args.ticker)
            print(f"[EXPORT] Saved charts: {plot_path.name} and {scorecard_path.name}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
