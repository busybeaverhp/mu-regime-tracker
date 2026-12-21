#!/usr/bin/env python3
"""
Micron ($MU) Historical Local Top & Bottom Indicator Backtester
===============================================================
Detects historical local tops and bottoms on $MU (via Tiingo Free REST API or
local OHLCV CSV files) and empirically ranks universal and $MU-specific
technical indicators on out-of-sample pivot precision, recall, lift over random
baseline, and forward 5/10/20-day return edge.

Usage Examples:
  1. Fetch 15+ years of adjusted $MU + $SOXX daily data via free Tiingo API:
     export TIINGO_API_KEY="your_free_tiingo_token"
     python3 mu_pivot_indicator_backtest.py --ticker MU --benchmark SOXX --start 2010-01-01 --plot

  2. Run from local CSV file(s) (Yahoo Finance, Tiingo, TradingView, or Sheets):
     python3 mu_pivot_indicator_backtest.py --csv MU_daily.csv --benchmark-csv SOXX_daily.csv --out-dir ./results

  3. Run self-contained synthetic validation demo (no API key or CSV required):
     python3 mu_pivot_indicator_backtest.py --demo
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
            "User-Agent": "MU-Pivot-Backtester/1.0",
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

    # Scale O/H/L proportionally if only Adj Close is adjusted (standard Yahoo CSV)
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
    """
    Identify ground-truth local tops and bottoms using symmetric +/- `window`
    fractal extrema filtered by a minimum subsequent reversal (`min_swing_pct`).

    Note: Future bars are ONLY used here to establish historical ground-truth
    targets. All technical indicators in Section 3 are strictly causal (<= bar t).
    """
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

        # Candidate Local Top: highest High in [i - window, i + window]
        if highs[i] == np.max(local_h) and (i - last_top_idx) >= cooldown:
            fwd_min_low = np.min(lows[i + 1 : min(n, i + 2 * window + 1)])
            drawdown = (highs[i] - fwd_min_low) / highs[i]
            prior_runup = (highs[i] - np.min(lows[max(0, i - 2 * window) : i])) / highs[i]
            if drawdown >= min_swing_pct and prior_runup >= min_swing_pct * 0.75:
                is_top[i] = True
                last_top_idx = i

        # Candidate Local Bottom: lowest Low in [i - window, i + window]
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
    """
    Compute live Weekly Wilder RSI(14) at every daily bar `t` with zero lookahead:
    uses completed prior-week Friday Wilder averages updated one step with
    `(Close[t] - Prev_Week_Close)`.
    """
    weekly_close = close.resample("W-FRI").last().dropna()
    w_delta = weekly_close.diff()
    w_gain = w_delta.clip(lower=0.0)
    w_loss = -w_delta.clip(upper=0.0)
    w_avg_gain = w_gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    w_avg_loss = w_loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    # Map each daily timestamp to the most recently completed prior week's Friday state
    week_period = close.index.to_period("W-FRI")
    prior_week_end = week_period.start_time - pd.Timedelta(days=3)  # Previous Friday

    w_state = pd.DataFrame(
        {"w_close": weekly_close, "w_avg_gain": w_avg_gain, "w_avg_loss": w_avg_loss}
    )
    # Use merge_asof backward on strictly prior week ends so intra-week bars never peek at Friday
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


def compute_event_anchored_vwap(df: pd.DataFrame, gap_thresh: float = 0.06, rvol_thresh: float = 1.8) -> pd.Series:
    """
    Causal Event-Anchored VWAP: pins VWAP to the most recent high-volume shock/gap
    candle (capturing $MU earnings repricings and memory-cycle guidance shocks).
    """
    typical_price = (df["High"] + df["Low"] + df["Close"]) / 3.0
    vol = df["Volume"].replace(0.0, 1.0)
    rvol = vol / vol.rolling(20, min_periods=5).mean()
    abs_ret = df["Close"].pct_change().abs().fillna(0.0)

    is_anchor = ((abs_ret >= gap_thresh) & (rvol >= rvol_thresh)).to_numpy()
    tp_arr = typical_price.to_numpy()
    vol_arr = vol.to_numpy()

    avwap = np.full(len(df), np.nan)
    cum_pv = 0.0
    cum_v = 0.0
    for i in range(len(df)):
        if i == 0 or is_anchor[i]:
            cum_pv = tp_arr[i] * vol_arr[i]
            cum_v = vol_arr[i]
        else:
            cum_pv += tp_arr[i] * vol_arr[i]
            cum_v += vol_arr[i]
        avwap[i] = cum_pv / cum_v if cum_v > 0 else tp_arr[i]

    return pd.Series(avwap, index=df.index, name="Event_AVWAP")


def engineer_features_and_signals(
    df: pd.DataFrame,
    benchmark_df: Optional[pd.DataFrame] = None,
) -> Tuple[pd.DataFrame, Dict[str, Tuple[pd.Series, pd.Series, str]]]:
    """
    Compute strictly causal technical features and return:
      - `feat`: full DataFrame of continuous indicator series
      - `signals`: dict mapping Indicator_Name -> (top_signal_bool, bottom_signal_bool, family)
    """
    feat = df.copy()
    close = feat["Close"]
    high = feat["High"]
    low = feat["Low"]
    vol = feat["Volume"].replace(0.0, np.nan).ffill().fillna(1.0)

    # Moving averages & ATR
    feat["EMA21"] = close.ewm(span=21, adjust=False).mean()
    feat["SMA50"] = close.rolling(50, min_periods=50).mean()
    feat["SMA200"] = close.rolling(200, min_periods=200).mean()

    tr = pd.concat(
        [(high - low), (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1
    ).max(axis=1)
    feat["ATR14"] = tr.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()

    # 1. Daily & Causal Live Weekly RSI
    feat["RSI14"] = wilder_rsi(close, 14)
    feat["Weekly_RSI14"] = causal_live_weekly_rsi(close, 14)

    # 2. MACD (12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    feat["MACD"] = ema12 - ema26
    feat["MACD_Signal"] = feat["MACD"].ewm(span=9, adjust=False).mean()
    feat["MACD_Hist"] = feat["MACD"] - feat["MACD_Signal"]

    # 3. Volatility & Mean-Reversion Extremes
    feat["SMA200_Ext"] = (close - feat["SMA200"]) / feat["SMA200"]
    bb_mid = close.rolling(20, min_periods=20).mean()
    bb_std = close.rolling(20, min_periods=20).std()
    bb_upper = bb_mid + 2.0 * bb_std
    bb_lower = bb_mid - 2.0 * bb_std
    feat["BB_PctB"] = (close - bb_lower) / (bb_upper - bb_lower).replace(0.0, np.nan)
    feat["ATR_Stretch_EMA21"] = (close - feat["EMA21"]) / feat["ATR14"].replace(0.0, np.nan)

    # 4. Volume, OBV & Event-Anchored VWAP
    feat["RVOL20"] = vol / vol.rolling(20, min_periods=10).mean()
    obv_step = np.sign(close.diff().fillna(0.0)) * vol
    feat["OBV"] = obv_step.cumsum()
    feat["Event_AVWAP"] = compute_event_anchored_vwap(feat)

    # 5. ADX Trend Regime
    feat["ADX14"], feat["Plus_DI14"], feat["Minus_DI14"] = compute_adx(feat, 14)

    bar_range = (high - low).replace(0.0, np.nan)
    close_loc = ((close - low) / bar_range).fillna(0.5)

    roll_high_20 = high.rolling(20, min_periods=20).max()
    roll_low_20 = low.rolling(20, min_periods=20).min()
    near_20d_high = high >= (0.985 * roll_high_20)
    near_20d_low = low <= (1.015 * roll_low_20)

    signals: Dict[str, Tuple[pd.Series, pd.Series, str]] = {}

    # --- Family A: Momentum & Divergence ---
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

    # --- Family B: Statistical Mean-Reversion & Volatility Extremes ---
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

    # --- Family C: Volume & Institutional Cost Basis ---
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

    # --- Family D: Regime-Conditioned & Sector Relative Strength ---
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
        rs_sma20 = rs_ratio.rolling(20, min_periods=20).mean()
        rs_prior_high = rs_ratio.shift(5).rolling(20, min_periods=10).max()
        rs_prior_low = rs_ratio.shift(5).rolling(20, min_periods=10).min()

        rs_top = near_20d_high & (rs_ratio < rs_prior_high * 0.975) & (rs_ratio < rs_sma20)
        rs_bot = near_20d_low & (rs_ratio > rs_prior_low * 1.025) & (rs_ratio > rs_sma20)
        signals["MU_vs_SOXX_RS_Divergence"] = (rs_top, rs_bot, "MU-Cycle")

    return feat, signals


# ---------------------------------------------------------------------------
# 4. Pivot Hit-Rate, Recall, Lift & Forward-Return Scoring Engine
# ---------------------------------------------------------------------------

def decluster_signals(sig: pd.Series, cooldown: int = 5) -> np.ndarray:
    """Collapse consecutive firing bars into discrete signal events separated by `cooldown` bars."""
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
    side: str  # "TOP" or "BOTTOM"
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
    """
    Score a de-clustered causal signal series against ground-truth pivots.
    A signal at bar `s` counts as a True Positive if a verified pivot `p` lies
    in `[s - post_tol, s + pre_tol]` (allowing up to `pre_tol` bars early lead
    or `post_tol` bars confirmation lag after the exact extreme bar).
    """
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
    """
    Evaluate all indicators across Full History as well as an Out-of-Sample (OOS)
    holdout slice (`train_ratio` split) so curve-fit indicators are exposed early.
    Excludes the trailing `window` bars where ground-truth fractals are not yet closed.
    """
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
        top_rows.append(row_t)

        row_b = full_b.__dict__.copy()
        row_b["oos_precision_pct"] = oos_b.precision_pct
        row_b["oos_win_20d_pct"] = oos_b.directional_win_20d_pct
        bot_rows.append(row_b)

    top_df = pd.DataFrame(top_rows).sort_values("composite_score", ascending=False).reset_index(drop=True)
    bot_df = pd.DataFrame(bot_rows).sort_values("composite_score", ascending=False).reset_index(drop=True)
    return top_df, bot_df


# ---------------------------------------------------------------------------
# 5. Live / Latest-Bar Market Regime Classifier (Feeding Step 4 Daily Task)
# ---------------------------------------------------------------------------

def classify_latest_regime(
    feat: pd.DataFrame,
    signals: Dict[str, Tuple[pd.Series, pd.Series, str]],
    top_ranking: pd.DataFrame,
    bot_ranking: pd.DataFrame,
) -> Dict[str, object]:
    """
    Classify the latest bar into UPTREND, DOWNTREND, or NEUTRAL using trend
    structure + active alerts from the top-3 empirically ranked pivot indicators.
    """
    latest = feat.iloc[-1]
    prev20 = feat.iloc[-21] if len(feat) > 21 else feat.iloc[0]

    trend_points = 0
    reasons: List[str] = []

    if pd.notna(latest["SMA50"]):
        if latest["Close"] > latest["SMA50"]:
            trend_points += 1
            reasons.append("Close > SMA50")
        else:
            trend_points -= 1
            reasons.append("Close < SMA50")

        sma50_rising = latest["SMA50"] > prev20["SMA50"] if pd.notna(prev20["SMA50"]) else False
        trend_points += 1 if sma50_rising else -1

    if pd.notna(latest["SMA200"]):
        trend_points += 1 if latest["Close"] > latest["SMA200"] else -1

    if latest["Close"] > latest["Event_AVWAP"]:
        trend_points += 1
        reasons.append("Above Event-AVWAP")
    else:
        trend_points -= 1
        reasons.append("Below Event-AVWAP")

    if "RS_SOXX" in feat.columns and pd.notna(latest["RS_SOXX"]):
        rs_sma20 = feat["RS_SOXX"].rolling(20).mean().iloc[-1]
        if pd.notna(rs_sma20):
            if latest["RS_SOXX"] >= rs_sma20:
                trend_points += 1
                reasons.append("Outperforming SOXX (20d)")
            else:
                trend_points -= 1
                reasons.append("Lagging SOXX (20d)")

    if trend_points >= 2:
        regime = "UPTREND"
    elif trend_points <= -2:
        regime = "DOWNTREND"
    else:
        regime = "NEUTRAL"

    top3_top_names = top_ranking.head(3)["indicator"].tolist()
    top3_bot_names = bot_ranking.head(3)["indicator"].tolist()

    recent_top_alerts = [
        name for name in top3_top_names if bool(signals[name][0].iloc[-5:].any())
    ]
    recent_bot_alerts = [
        name for name in top3_bot_names if bool(signals[name][1].iloc[-5:].any())
    ]

    return {
        "as_of_date": str(feat.index[-1].date()),
        "close": round(float(latest["Close"]), 2),
        "regime": regime,
        "trend_score": int(trend_points),
        "rsi14": round(float(latest["RSI14"]), 1),
        "weekly_rsi14": round(float(latest["Weekly_RSI14"]), 1),
        "sma200_ext_pct": round(float(latest["SMA200_Ext"] * 100.0), 1) if pd.notna(latest["SMA200_Ext"]) else None,
        "adx14": round(float(latest["ADX14"]), 1) if pd.notna(latest["ADX14"]) else None,
        "structure_drivers": reasons,
        "active_top_warnings_5d": recent_top_alerts,
        "active_bottom_signals_5d": recent_bot_alerts,
    }


# ---------------------------------------------------------------------------
# 6. Reporting, CSV Export & Optional Diagnostic Chart
# ---------------------------------------------------------------------------

def print_leaderboard(title: str, df: pd.DataFrame) -> None:
    print(f"\n{'=' * 104}")
    print(f" {title}")
    print(f"{'=' * 104}")
    cols = [
        "indicator",
        "family",
        "n_signals",
        "precision_pct",
        "recall_pct",
        "lift_vs_random",
        "fwd_10d_pct",
        "fwd_20d_pct",
        "directional_win_20d_pct",
        "oos_precision_pct",
        "composite_score",
    ]
    headers = {
        "indicator": "Indicator",
        "family": "Family",
        "n_signals": "Sigs",
        "precision_pct": "Hit%",
        "recall_pct": "Recall%",
        "lift_vs_random": "Lift",
        "fwd_10d_pct": "Fwd10d%",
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
# 7. CLI Entrypoint
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Backtest & rank technical indicators governing historical local tops and bottoms on $MU."
    )
    parser.add_argument("--ticker", default="MU", help="Primary stock ticker for Tiingo fetch (default: MU).")
    parser.add_argument("--benchmark", default="SOXX", help="Semiconductor benchmark ticker for relative strength (default: SOXX; pass '' to skip).")
    parser.add_argument("--tiingo-key", default=os.environ.get("TIINGO_API_KEY", ""), help="Tiingo API key (or set TIINGO_API_KEY env var).")
    parser.add_argument("--start", default="2010-01-01", help="Start date YYYY-MM-DD for Tiingo historical pull.")
    parser.add_argument("--end", default=None, help="Optional end date YYYY-MM-DD.")
    parser.add_argument("--csv", default=None, help="Path to local OHLCV CSV file for $MU (bypasses Tiingo).")
    parser.add_argument("--benchmark-csv", default=None, help="Optional path to local OHLCV CSV file for benchmark (e.g., SOXX).")
    parser.add_argument("--demo", action="store_true", help="Run on synthetic cyclical semiconductor data to verify pipeline offline.")
    parser.add_argument("--window", type=int, default=15, help="Symmetric fractal window in trading days for local pivots (default: 15).")
    parser.add_argument("--min-swing", type=float, default=0.12, help="Minimum reversal swing fraction to qualify as a true top/bottom (default: 0.12 = 12%%).")
    parser.add_argument("--train-ratio", type=float, default=0.70, help="Chronological discovery vs. out-of-sample split ratio (default: 0.70).")
    parser.add_argument("--out-dir", default=None, help="Optional directory to export CSV rankings, pivot log, and JSON regime state.")
    parser.add_argument("--plot", action="store_true", help="Save a diagnostic PNG chart of pivots and top indicators.")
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
    regime_state = classify_latest_regime(feat, signals, top_ranking, bot_ranking)

    n_tops = int(pivots["Is_Local_Top"].sum())
    n_bots = int(pivots["Is_Local_Bottom"].sum())
    print(
        f"\n[SUMMARY] Source: {source_label} | Bars: {len(mu_df)} "
        f"({mu_df.index[0].date()} -> {mu_df.index[-1].date()}) | "
        f"Verified Local Tops: {n_tops} | Verified Local Bottoms: {n_bots}"
    )

    print_leaderboard(f"${args.ticker} LOCAL TOP INDICATORS — RANKED BY PREDICTIVE SCORE", top_ranking)
    print_leaderboard(f"${args.ticker} LOCAL BOTTOM INDICATORS — RANKED BY PREDICTIVE SCORE", bot_ranking)

    print(f"\n{'=' * 104}")
    print(f" LATEST DAILY MARKET REGIME SNAPSHOT (As of {regime_state['as_of_date']})")
    print(f"{'=' * 104}")
    print(
        f" Close: ${regime_state['close']} | State: {regime_state['regime']} "
        f"(Trend Score: {regime_state['trend_score']:+d}) | "
        f"Daily RSI(14): {regime_state['rsi14']} | Weekly RSI(14): {regime_state['weekly_rsi14']} | "
        f"SMA200 Ext: {regime_state['sma200_ext_pct']}% | ADX(14): {regime_state['adx14']}"
    )
    print(f" Structure Drivers       : {', '.join(regime_state['structure_drivers'])}")
    print(f" Top-3 Top Warnings (5d) : {regime_state['active_top_warnings_5d'] or 'None active'}")
    print(f" Top-3 Bottom Sigs  (5d) : {regime_state['active_bottom_signals_5d'] or 'None active'}")

    if args.out_dir or args.plot:
        out_dir = Path(args.out_dir or ".")
        out_dir.mkdir(parents=True, exist_ok=True)
        if args.out_dir:
            top_ranking.to_csv(out_dir / f"{args.ticker.lower()}_top_indicator_rankings.csv", index=False)
            bot_ranking.to_csv(out_dir / f"{args.ticker.lower()}_bottom_indicator_rankings.csv", index=False)
            pivot_events = pivots[pivots["Is_Local_Top"] | pivots["Is_Local_Bottom"]].copy()
            pivot_events["Pivot_Type"] = np.where(pivot_events["Is_Local_Top"], "LOCAL_TOP", "LOCAL_BOTTOM")
            pivot_events[["Close", "Pivot_Type"]].to_csv(out_dir / f"{args.ticker.lower()}_historical_pivots.csv")
            with open(out_dir / f"{args.ticker.lower()}_latest_regime.json", "w", encoding="utf-8") as f:
                json.dump(regime_state, f, indent=2)
            print(f"\n[EXPORT] Saved CSV rankings, historical pivots, and regime JSON to: {out_dir.resolve()}")

        if args.plot:
            plot_path = out_dir / f"{args.ticker.lower()}_pivot_backtest_chart.png"
            save_diagnostic_plot(feat, pivots, top_ranking, bot_ranking, plot_path, ticker=args.ticker)
            print(f"[EXPORT] Saved diagnostic chart to: {plot_path.resolve()}")

    return 0


if __name__ == "__main__":
    sys.exit(main())