# Micron (`$MU`) Self-Evolving Market Regime & Three-Governor Engine

An automated, self-evaluating quantitative market regime pipeline for **Micron Technology (`NASDAQ: MU`)** that classifies daily price action into contiguous, multi-week **`UPTREND`**, **`DOWNTREND`**, or **`NEUTRAL`** campaigns—delivering morning regime briefings to **Google Tasks**, publishing an AI-synthesized daily governance audit, and evolving both its feature weights and underlying model architecture under strict out-of-sample anti-overfitting guardrails.

---

## Part I — Executive Summary (Architecture & Quantitative Thesis)

### 1. Purpose & First-Principles Motivation ("Building the Right Thing")

Semiconductor memory equities like Micron (`$MU`) exhibit violent multi-quarter boom-bust cycles driven by DRAM/HBM pricing inflections, capital expenditure cycles, and macro credit liquidity, interspersed with choppy consolidation ranges.

Early empirical testing across 16+ years of split- and dividend-adjusted daily history (`2010–2026`, 77 fractal tops and 80 fractal bottoms with $\ge 12\%$ reversal swings) exposed three structural flaws in conventional single-stock technical systems:

1. **Hindsight vs. Foresight**: Classic single-stock trend and oscillator rules (`EMA21 vs. SMA50`, raw `RSI 70/30`, Donchian channels, static MACD crossovers) describe *past* price movement rather than predicting *forward* risk-adjusted payoffs. On real `2010–2026` out-of-sample data, `MU_EMA21_vs_SMA50` carries a purged Spearman Information Coefficient (`IC`) of `+0.0050`—statistically indistinguishable from a coinflip (`v2.0` achieved `34.9%` 6-month walk-forward accuracy; `v2.1` reached `44.3%` with sub-50% directional hit rates).
2. **The "Barcode" Whipsaw Trap**: Stateless day-by-day indicator scoring flickers rapidly between green (`UPTREND`), yellow (`NEUTRAL`), and red (`DOWNTREND`) stripes inside active trends. Even when an underlying signal has slight statistical lift, daily regime flickering destroys real-world actionability and bleeds capital through whipsaw transitions.
3. **Parameter Tuning Cannot Rescue a Suboptimal Framework**: Optimizing thresholds inside one fixed heuristic hits an immediate ceiling when market regimes shift. A durable predictive engine must continuously evaluate **both** its input signals **and** its governing model classes—demoting decayed indicators, promoting cross-asset leading drivers, and swapping model frameworks when an alternative proves superior out of sample.

### 2. The Three-Governor Architecture

Instead of relying on a single static indicator formula, `mu-regime-tracker` separates daily decision-making into three orthogonal governance layers evaluated against **20-trading-day Triple-Barrier payoffs** ($+2.0\text{ ATR}$ upper profit barrier, $-1.5\text{ ATR}$ lower stop barrier, normalized in volatility units):

| Governor Layer | Core Question Answered Daily | Mechanism & Anti-Overfitting Rule | Output Artifact |
| :--- | :--- | :--- | :--- |
| **1. Signal Governor** (`evaluate_signal_governor`) | *Which features actually predict forward 20-day `$MU` payoffs right now, and which have decayed into noise?* | Scores a 17-feature pool (internal `$MU` structure + cross-asset lead-lag feeds: `SOXX`, `WDC`, `NVDA`, `HYG`, `IEF`) via rolling 21-bar purged Spearman `IC` (`45%` full history + `55%` recent 2-year window). Automatically mutes features with `\|blended_ic\| < 0.04` or destructive full-vs-recent sign flips. | `results/v3_signal_governor_rankings.csv` |
| **2. Framework Governor** (`run_competing_frameworks` & `score_framework_arena`) | *Which quantitative model family is earning the highest risk-adjusted Expected Value out of sample?* | Runs 5 competing model architectures daily in a walk-forward **Champion–Challenger Arena**, grading each on purged 1-year and 3-year Triple-Barrier Net Expected Value (`ATR/bar`, net of `0.15 ATR` per regime flip) and Profit Factor. Promotes a Challenger over the incumbent Champion only if it clears a `+4.0`-point anti-thrashing buffer. | `results/v3_framework_arena_standings.csv` & `results/governor_state.json` |
| **3. Stability Governor** (`apply_hysteresis_solid_zones`) | *How do we express conviction as clean, holdable multi-week campaigns without yellow barcode stripes?* | Passes raw model conviction (`[-1, +1]`) through an asymmetric hysteresis state machine (`enter = ±0.26`, `exit = ∓0.10`, `min_hold = 8` bars) paired with a trailing Chandelier ATR stop (`2.1x–3.5x ATR`). Separates contiguous macro campaigns (\~16 trading days/block) from non-flipping tactical exhaustion alerts (`tactical_sizing_note`). | `results/mu_prediction_scorecard.png` & `results/mu_latest_regime.json` |

### 3. Competing Model Frameworks in the Daily Arena

Every weekday run evaluates five distinct model classes side-by-side over the exact same purged out-of-sample evaluation windows:

* **`F5_CreditPeer_GatedChandelier` (Current Live Champion)**: Combines a strictly sign-constrained (`w >= 0`) 5-factor `$MU` structural trend spine with a non-inverting **Cross-Asset Credit & Memory-Peer Gate** (`HYG/IEF` high-yield credit spread, `WDC` NAND peer momentum, `WDC vs. MU` 5-day lead spread, and `MU/SOXX` relative strength). When credit and memory peers confirm `$MU`'s trend, conviction scales up and the trailing Chandelier stop widens up to `3.5x ATR`; when cross-asset feeds diverge against `$MU`, conviction dampens toward neutral without inverting sign and the Chandelier stop tightens down to `2.1x ATR` to harvest gains ahead of V-reversals.
* **`F1_Chandelier_Trend` (Structural Trend Baseline)**: Equal-weighted internal trend composite (`EMA21/SMA50`, `SMA50` slope, tactical rolling VWAP distance, 40-day Donchian position) governed by a fixed `3.2x ATR` Chandelier trailing stop.
* **`F4_Adaptive_MetaEnsemble`**: Walk-forward meta-allocator that dynamically weights `F1`, `F2`, and `F3` every 20 trading days proportional to their trailing 1-year purged Triple-Barrier Expected Value.
* **`F2_CrossAsset_RidgeML`**: Walk-forward $L_2$-regularized (`alpha = 80.0`) Ridge Regression refit every 20 bars strictly on purged `ACTIVE_DRIVER` features (`|IC| >= 0.04`), scaled via zero-centered rolling RMS normalization to preserve directional payoff signs under shrinkage.
* **`F3_AsymCredit_DownGated`**: Asymmetric Credit-Gated Chandelier that reuses `F5`'s sign-constrained trend spine and non-inverting credit/peer gate for `UPTREND` entries (`+0.26`), but only enters `DOWNTREND` on stricter `-0.38` conviction **plus** causal `HYG/IEF` credit-stress confirmation (`credit_z <= -0.15`, or `credit_z <= 0` with gate `<= -0.25`), parking mild pullbacks in `NEUTRAL`. Confirmed shorts use a tighter `1.9x–2.5x ATR` Chandelier cover and exit at conviction `>= -0.05`.

### 4. Dual-Loop Automation Topology

The system separates **deterministic daily production inference** (Loop A) from **structural codebase evolution** (Loop B) so live morning signals never break while new model architectures are researched autonomously:

```mermaid
flowchart TB
    subgraph LoopA["Loop A: Daily Production Pipeline (Weekdays 22:23 UTC)"]
        T["Tiingo Free REST API (2010-Present Daily OHLCV: MU, SOXX, WDC, NVDA, HYG, IEF)"] --> E["mu_pivot_indicator_backtest.py (GitHub Actions)"]
        E --> G1["Governor 1: Signal Governor (Purged Spearman IC Filter)"]
        E --> G2["Governor 2: Framework Arena (5-Model OOS EV & Profit Factor)"]
        G1 --> G3["Governor 3: Stability Governor (Hysteresis + Chandelier Solid Zones)"]
        G2 --> G3
        G3 --> R["results/ Artifacts (JSON State, 20d Call Ledger, PNG Scorecard)"]
        R --> AI["Free Gemini Flash API (Executive Briefing -> daily_governor_report.md)"]
        R --> GAS["Google Apps Script (6:00-7:00 AM GMT+7 Trigger)"]
        GAS --> GT["Google Tasks ($MU Regime Card + 20-Day Miss Post-Mortem Alerts)"]
    end

    subgraph LoopB["Loop B: Weekly Autonomous R&D (Google Antigravity Remote Agents)"]
        R --> AG["Antigravity Cloud VM (Reads AGENTS.md + Live Standings & Miss Ledger)"]
        AG --> CH["Implements Causal Challenger Branch (challenger/f6-...)"]
        CH --> GATE["Real-Market Tiingo Purged OOS Gate (1Y & 3Y PF, Solid Block >= 12d, Schema Checks)"]
        GATE -->|"Passes All Gates"| PR["Opens GitHub Pull Request for Human Review"]
        GATE -->|"Fails Any Gate"| REJ["Discards Branch & Logs Quantitative Post-Mortem"]
        PR -->|"Merged to main"| E
    end
```

### 5. Empirical Progression & Key Quantitative Discoveries (`2010–2026` Real Market Data)

| System Generation | Governing Paradigm | Real-Market Purged Benchmark | Avg Campaign Block | Key Empirical Lesson |
| :--- | :--- | :--- | :--- | :--- |
| **`v2.0` Baseline** | Fixed single-stock trend + raw oscillators | `34.9%` 6M walk-forward accuracy | \~3–5d (barcode flicker) | Raw overbought `RSI > 70` has `0.93x` top lift (worse than random) during memory super-cycles. |
| **`v2.1` Horizon-Aligned** | 20d `EMA21/SMA50` + 30d rolling VWAP | `44.3%` 6M accuracy (`26.1%` UP, `45.0%` DOWN) | \~4–6d (yellow stripes) | Internal `$MU` moving averages lag violent cycle turns (`IC = +0.0050`). |
| **`v3.0` (`F1` Champion)** | Three Governors + `3.2x ATR` Chandelier Hysteresis | **`1.45` 1Y PF** \| `56.7%` 1Y Win \| `+0.179 ATR` 1Y EV (`-0.043` 3Y EV) | **`15.8` trading days** | Stateful hysteresis eliminates yellow stripes and captures full multi-month swings, but gives back ATR at V-reversals. |
| **`v3.1` (`F5` Champion)** | Sign-constrained trend + `HYG/IEF` & `WDC` gating | **`1.54` 1Y PF** \| **`59.1%` 1Y Win** \| **`+0.218 ATR` 1Y EV** (`-0.015` 3Y EV) | **`15.8` trading days** | Cross-asset credit (`HYG/IEF` 2Y `IC +0.1686`) and NAND peer momentum (`WDC` 2Y `IC +0.1045`) lead `$MU` turns, raising 1Y `UPTREND` payoff by `+31%` (`+0.979 ATR/bar`) and cutting 3Y drag by `65%`. |

---

## Part II — AI Helper Agent Technical Debriefing & Contributor Guide

This section briefs autonomous software engineering and quantitative research agents (**Google Antigravity Remote Agents**, **Gemini**, **Claude**, **Codex**, and **GitHub Copilot**) on the exact repository structure, causal math rules, downstream integration contracts, and past R&D post-mortems required to safely build, test, and propose upgrades. Always read this section together with `AGENTS.md` at the repository root before modifying any code.

### 1. Repository & External Integration Map

* **`mu_pivot_indicator_backtest.py`**: Self-contained Python 3.12 quantitative engine (`numpy`, `pandas`, `scipy`, `matplotlib`, plus standard-library `urllib` clients for Tiingo and Google AI Studio Gemini REST APIs).
* **`AGENTS.md`**: Root agent guardrail file automatically loaded by Google Antigravity Remote Agents (`< 24 KB`).
* **`.agents/environment.json`**: Cloud VM bootstrap specification (`python3 -m pip install --no-input pandas numpy matplotlib scipy`).
* **`.github/workflows/daily_mu_regime.yml`**: Weekday GitHub Actions workflow (`cron: '23 22 * * 1-5'` + `workflow_dispatch`) injecting `TIINGO_API_KEY` and `GEMINI_API_KEY` secrets, running `--ticker MU --peers SOXX,WDC,NVDA,HYG,IEF --start 2010-01-01 --out-dir ./results --plot`, publishing `daily_governor_report.md` to `$GITHUB_STEP_SUMMARY`, and committing updated `results/` artifacts to `main`.
* **`results/` (Owned Exclusively by GitHub Actions on `main`)**:
  * `mu_latest_regime.json` — Live snapshot consumed every morning by Google Apps Script.
  * `mu_prediction_ledger.csv` — Append/upsert forward-tracking ledger grading live calls 5 and 20 trading days forward.
  * `governor_state.json` — Persistent state tracking the incumbent `champion_framework` across daily runs (required for the `+4.0`-point anti-thrashing promotion buffer).
  * `daily_governor_report.md` — Executive report generated by free-tier Gemini models (`gemini-3.8-flash` → `gemini-3.6-flash` → `gemini-3.5-flash-lite`) with 3-attempt exponential backoff (`3s, 8s, 16s`) and deterministic fallback.
  * `v3_framework_arena_standings.csv` & `v3_signal_governor_rankings.csv` — Full numerical telemetry tables.
  * `mu_prediction_scorecard.png` & `mu_pivot_backtest_chart.png` — Visual campaign ribbon, Arena bar chart, and log-scale historical pivot charts.
* **Downstream Consumer (External Google Apps Script — `MU Regime Tasks Sync`)**: Runs daily between `6:00 AM` and `7:00 AM` (`GMT+07:00`), fetching `results/mu_latest_regime.json` and `results/mu_prediction_ledger.csv` via the GitHub Contents API to create morning `$MU Regime Tracker` tasks and 20-day post-mortem reminders in Google Tasks.

### 2. Function-Level Call Graph (`mu_pivot_indicator_backtest.py`)

1. **Data Ingestion (`fetch_tiingo_daily`, `generate_demo_multi_asset_data`)**: Pulls split/dividend-adjusted daily `Open, High, Low, Close, Volume` for `MU` and cross-asset peers (`SOXX, WDC, NVDA, HYG, IEF`) from `2010-01-01` onward, aligning peer series to `MU` trading dates via forward-fill (`ffill`) with zero look-ahead.
2. **Causal Feature Engineering (`build_feature_matrix`)**: Computes base indicators (`ATR14`, `RSI14`, `Weekly_RSI14`, `SMA50`, `SMA200`, `ADX14`, `Tactical_VWAP`, `Event_AVWAP`), constructs the 17-column rolling z-scored feature matrix `X_feat` (`clip(-3.5, 3.5)` using strictly trailing rolling windows), and extracts non-regime-flipping tactical exhaustion sniper badges (`RVOL_Climax_Top`, `BB_PctB_Top_Reject`, `RVOL_Capitulation_Bottom`, `ADX_Exhaustion_Bottom`).
3. **Triple-Barrier Target Construction (`compute_triple_barrier_targets`)**: Evaluates forward path $[t+1, t+20]$ for each historical bar $t$: records $+2.0\text{ ATR}$ if high hits `Close[t] + 2.0 * ATR14[t]` first, $-1.5\text{ ATR}$ if low hits `Close[t] - 1.5 * ATR14[t]` first, or `(Close[t+20] - Close[t]) / ATR14[t]` clipped to $[-2.5, +2.5]$ at vertical expiry. Note: `ATR_Payoff[t]` depends on prices up to $t + 20$ (`TB_HORIZON_DAYS = 20`) and is `NaN` on the final 20 bars.
4. **Governor 1 (`evaluate_signal_governor`)**: Computes purged Spearman rank correlation between `X_feat[:, j]` and `targets["ATR_Payoff"]` strictly up to `eval_end = as_of_idx - PURGE_EMBARGO_BARS` (`PURGE_EMBARGO_BARS = 21`). Marks features `ACTIVE_DRIVER` when `|0.45 * ic_full + 0.55 * ic_recent_2y| >= 0.04` and `(ic_full * ic_recent_2y) >= -0.01`.
5. **Governor 2 & Governor 3 (`run_competing_frameworks`, `apply_hysteresis_solid_zones`, `score_framework_arena`)**: Generates causal daily conviction arrays `conv_map[name]`, maps each to `["UPTREND", "DOWNTREND", "NEUTRAL"]` via `apply_hysteresis_solid_zones()`, scores purged 1-year (`252` bars) and 3-year (`756` bars) windows ending at `n - 21` via:

   $$
   \text{TournamentScore} = 100 \cdot (0.60 \cdot \text{NetEV}_{1\text{Y}} + 0.40 \cdot \text{NetEV}_{3\text{Y}}) + 15 \cdot (\text{PF}_{1\text{Y}} - 1.0) + \min(0.25 \cdot \text{AvgBlockDays}_{1\text{Y}}, 10.0)
   $$

   where $\text{NetEV} = \mathbb{E}[\text{pos}_t \cdot \text{ATR\_Payoff}_t] - \frac{\text{Flips} \times 0.15}{\text{Bars} / 5}$.
6. **Reporting & Ledger (`call_gemini_free_api`, `generate_daily_executive_report`, `update_prediction_ledger`, `save_v3_scorecard_plot`)**: Writes all JSON/CSV/Markdown/PNG outputs.

### 3. Non-Negotiable Invariants & Data Contracts (Hard Guardrails)

Any PR or automated agent run that violates any of these four rules must be rejected:

1. **Strict Causality & 21-Bar Purged Embargo (`PURGE_EMBARGO_BARS = 21`)**:
   * Every feature at index `t` must depend exclusively on data at indices `<= t`.
   * Whenever fitting weights, computing Spearman `IC`, or scoring models at bar `t`, training targets **must stop at `end_train = t - 21`** (`[start : t - 21)`). Never include bars `[t - 21 : t]` in training or `IC` estimation, because their 20-day forward Triple-Barrier outcomes overlap bar `t` and leak future price direction.
2. **Google Tasks JSON Schema (`results/mu_latest_regime.json`)**:
   * Must always remain valid JSON containing these 11 required keys (plus v3 keys `champion_framework`, `campaign_day`, `conviction_score`, `tactical_sizing_note`): `as_of_date`, `close`, `regime` (`"UPTREND" | "DOWNTREND" | "NEUTRAL"`), `trend_score` (`int` in `[-5, 5]`), `rsi14`, `weekly_rsi14`, `sma200_ext_pct`, `adx14`, `structure_drivers` (`list[str]`), `active_top_warnings_5d` (`list[str]`), `active_bottom_signals_5d` (`list[str]`).
3. **Ledger CSV Schema (`results/mu_prediction_ledger.csv`)**:
   * Must preserve the exact 14-column header: `Date,Close,Predicted_Regime,Trend_Score,RSI14,Weekly_RSI14,SMA200_Ext_Pct,ADX14,Top_Warnings,Bottom_Signals,Fwd_5d_Pct,Fwd_20d_Pct,Evaluation_20d,Post_Mortem_Tag`
   * Never overwrite non-empty user-entered `Post_Mortem_Tag` values on historical rows.
4. **Branch & `results/` Hygiene**:
   * Always run agent evaluations against `/tmp/<eval_dir>` (`--out-dir /tmp/...`). Never stage or commit modified files inside `results/` on a feature branch or PR (`git checkout -- results/` before committing); `daily_mu_regime.yml` is the sole writer to `results/` on `main`.

### 4. Lessons from Past R&D Post-Mortems (Do Not Repeat)

* **Post-Mortem #1 — Never Promote on Synthetic `--demo` Scores Alone**: An early Challenger (`F5_ActiveIC_Chandelier`, evaluated in `PR #2`) weighted raw z-scored features directly by signed `blended_ic` without an intercept term. On synthetic `--demo` data it scored `1Y PF = 3.93` (`+0.840 ATR`), but on **real `2010–2026` Tiingo market data** it collapsed to `1Y PF = 0.71` (`-0.244 ATR` 1Y EV, `23` flips/yr) and was automatically rejected. **Rule**: `--demo` is strictly an offline schema/execution test. Every Challenger PR **must** be validated on real Tiingo multi-asset data (`TIINGO_API_KEY` set in the agent environment).
* **Post-Mortem #2 — Never Invert Trend Feature Signs via Negative Rolling IC**: During choppy 2-year sub-periods, trailing Spearman `IC` on trend/momentum features temporarily dips negative (`-0.05` to `-0.15`). Multiplying raw momentum z-scores by negative `IC` turns a trend model into an un-intercepted contrarian short-seller during secular semiconductor rallies. **Rule**: Keep directional trend spine weights strictly non-negative (`assert (w_trend >= 0).all()`), and use cross-asset signals (`HYG/IEF`, `WDC`, `SOXX`) as **conviction dampers (`0.35x–1.20x`) and dynamic Chandelier stop-tighteners** rather than sign inverters (proven in `PR #3` where `F5_CreditPeer_GatedChandelier` jumped from `0.71` PF to **`1.54` PF**).
* **Post-Mortem #3 — Gemini 3.x Thinking-Token Budget**: In Google AI Studio's `v1beta` REST API, `generationConfig.maxOutputTokens` caps **internal thinking tokens + visible output tokens combined** on Gemini 3.x Flash models. Setting `maxOutputTokens: 700` caused `gemini-3.6-flash` to spend \~685 tokens thinking and truncate visible text at 36 characters (`commit 39c896e`). **Rule**: Keep `maxOutputTokens >= 2500`, strip thought parts (`[p.get("text", "") for p in parts if not p.get("thought")]`), and verify `finishReason != "MAX_TOKENS"` and `len(text) >= 160` before accepting API output.

### 5. Verification Commands, Promotion Gate & Active R&D Roadmap

Before opening any Challenger Pull Request (`challenger/<date>-<slug>`), execute both runs inside the cloud VM:

```bash
# 1. Real-market 2010-present purged Out-of-Sample evaluation (requires TIINGO_API_KEY)
python3 mu_pivot_indicator_backtest.py \
  --ticker MU \
  --peers SOXX,WDC,NVDA,HYG,IEF \
  --start 2010-01-01 \
  --out-dir /tmp/challenger_real \
  --plot

# 2. Offline synthetic regression & contract check
python3 mu_pivot_indicator_backtest.py \
  --demo \
  --out-dir /tmp/challenger_demo \
  --plot
```

**Mandatory Real-Market PR Promotion Gate (`/tmp/challenger_real/v3_framework_arena_standings.csv`)**:

* `profit_factor_1y > 1.05` **and** beats the incumbent Champion's `profit_factor_1y` (or materially lifts `net_ev_3y_atr` above `0.000 ATR` while keeping `profit_factor_1y >= 1.35`)
* 3-year purged Out-of-Sample Profit Factor `> 1.05`
* `avg_campaign_days_1y >= 12.0` trading days (solid contiguous regime campaigns)
* All 11 JSON keys, 14 CSV columns, and `mu_prediction_scorecard.png` subplot labels verified clean

**High-Priority Open R&D Frontiers for Future Agent Sessions**:

1. **Asymmetric Short-Side Credit Gating (Solving the Remaining `-0.015 ATR` 3Y Drag)**: Regime decomposition in `PR #3` revealed that `F5_CreditPeer_GatedChandelier` earns **`+0.979 ATR/bar` (1Y)** and **`+0.474 ATR/bar` (3Y)** on `UPTREND` bars, whereas `DOWNTREND` bars average **`-0.130 ATR` (1Y)** and **`-0.512 ATR` (3Y)** because symmetric `-0.26` entry thresholds initiate shorts during mild pullbacks against `$MU`'s secular AI-memory upward drift. Replacing losing `F3_VolRegime_Markov` (`1Y PF = 0.92`, Score `-10.26`) with an **Asymmetric Down-Gated Challenger**—keeping `UPTREND` entry at `+0.26`, requiring stricter `-0.38` conviction *plus* confirmed credit stress (`HYG/IEF` gate `< -0.15`) to enter `DOWNTREND`, and parking mild pullbacks in `NEUTRAL`—is the highest-conviction path to positive 3-year Net EV. *(Implemented as `F3_AsymCredit_DownGated` in branch `challenger/f3-asym-credit-downgated`: real-market `1Y PF 1.86`, `+0.227 ATR` 1Y EV, `+0.075 ATR` 3Y EV, 3Y PF `1.25`.)*
2. **Semiconductor Capex & Storage Lead-Lag Expansion**: Evaluate free Tiingo daily series for wafer-fab equipment leaders (`KLAC`, `LRCX`, `AMAT`) and storage/memory peers (`STX`, `SMH`) through `evaluate_signal_governor()` to test whether semi-equipment capex breadth leads `$MU` cycle peaks with `|IC| >= 0.05`.
3. **Closed-Loop Post-Mortem Penalty Integration**: As live rows in `results/mu_prediction_ledger.csv` mature past 20 trading days and accumulate `Post_Mortem_Tag` classifications (`MACRO_SOXX_SHOCK`, `EARNINGS_OR_MEMORY_NEWS`, `PREMATURE_COUNTERTREND`, `LOW_ADX_WHIPSAW`), feed recurring miss clusters directly into Governor 3's hysteresis thresholds.
