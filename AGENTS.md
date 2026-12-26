# AGENTS.md — \$MU Self-Evolving v3 Regime & Governor Specification

This file instructs autonomous coding agents (**Google Jules**, **Google Antigravity**, and **Gemini CLI**) on the architecture, anti-overfitting guardrails, and strict data contracts of `mu-regime-tracker`.

## 1. System Mission

Predict actionable, contiguous multi-week **UPTREND**, **DOWNTREND**, or **NEUTRAL** regimes for Micron (`$MU`) using cross-asset lead-lag data (`SOXX`, `WDC`, `NVDA`, `HYG`, `IEF`) and a self-evaluating Three-Governor tournament—delivering daily summaries to Google Tasks and an AI executive report (`results/daily_governor_report.md`).

## 2. Three-Governor Architecture (`mu_pivot_indicator_backtest.py`)

1. **Signal Governor (`evaluate_signal_governor`)**: Scores candidate features via strictly purged Out-of-Sample Spearman Information Coefficient (`IC`) against Triple-Barrier (`+2.0 ATR` / `-1.5 ATR` over 20 trading days) payoffs. Automatically mutes decayed signals (`|IC| < 0.04` or sign-flipping) and activates leading cross-asset or structural drivers.
2. **Framework Governor (`run_competing_frameworks` & `score_framework_arena`)**: Runs competing model classes side-by-side (`F1_Chandelier_Trend`, `F2_CrossAsset_RidgeML`, `F3_AsymCredit_DownGated`, `F4_Adaptive_MetaEnsemble`, `F5_CreditPeer_GatedChandelier`) and promotes a Challenger to live **Champion** in `results/governor_state.json` only when it beats the incumbent on purged Out-of-Sample Net Expected Value and Profit Factor beyond a `4.0`-point anti-thrashing buffer.
3. **Stability Governor (`apply_hysteresis_solid_zones`)**: Enforces asymmetric entry/exit hysteresis (`min_hold_bars`, trailing `3.2x ATR` Chandelier stop) so macro regimes form contiguous solid green/red blocks rather than daily barcode stripes. Tactical exhaustion snipers attach to `tactical_sizing_note` rather than flipping the macro regime color.

## 3. Mandatory Quantitative & Integration Guardrails (Never Violate)

* **Strict Causality & Purged Embargo**: Every feature at bar `t` must be computed strictly from bars `<= t`. Any model refit or IC evaluation at bar `t` MUST exclude bars `[t - 21 : t]` (`PURGE_EMBARGO_BARS = 21`) so overlapping 20-day Triple-Barrier forward payoffs never leak into training weights.
* **Google Tasks JSON Contract (`results/mu_latest_regime.json`)**: A downstream Google Apps Script (`MU Regime Tasks Sync`) reads `results/mu_latest_regime.json` and `results/mu_prediction_ledger.csv` every morning. Never remove or rename these required keys in `mu_latest_regime.json`:
  * `as_of_date` (`YYYY-MM-DD`), `close` (float), `regime` (`"UPTREND" | "DOWNTREND" | "NEUTRAL"`), `trend_score` (int), `rsi14`, `weekly_rsi14`, `sma200_ext_pct`, `adx14`, `structure_drivers` (list of strings), `active_top_warnings_5d` (list), `active_bottom_signals_5d` (list).
* **Ledger Schema (`results/mu_prediction_ledger.csv`)**: Keep exact header names (`Date,Close,Predicted_Regime,Trend_Score,RSI14,Weekly_RSI14,SMA200_Ext_Pct,ADX14,Top_Warnings,Bottom_Signals,Fwd_5d_Pct,Fwd_20d_Pct,Evaluation_20d,Post_Mortem_Tag`) and always preserve existing user-entered `Post_Mortem_Tag` strings.
* **Adding New Challengers**: When adding a new Challenger (`F5_...`), register it inside `run_competing_frameworks()`, verify via `--demo --plot` that its 1Y & 3Y purged OOS Profit Factor > `1.05` and average solid block duration >= `12` trading days, and submit changes via a Pull Request rather than pushing untested edits directly to `main`.
