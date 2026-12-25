# $MU Self-Evolving v3 Daily Governor Report — 2026-12-24

**Live Regime:** `DOWNTREND` (Day `12` of Solid Block) | **$MU Close:** `$760.19` | **Live Champion:** `F5_CreditPeer_GatedChandelier`
**Framework Governor Action:** `PROMOTED_OR_CONFIRMED:F5_CreditPeer_GatedChandelier`
**Tactical Sizing Badge (Non-Regime-Flipping):** `Hold Solid Campaign`

## 1. Executive Synthesis (Gemini API (gemini-3.6-flash))

* **Champion Call & Edge:** `F5_CreditPeer_GatedChandelier` maintains a confirmed `DOWNTREND` on Day 12 of its solid campaign ($MU close: $760.19). F5 leads the arena with a Tournament Score of 24.37, delivering a 1Y Net EV of 0.216 ATR (3Y: -0.012 ATR), 1.53 Profit Factor, and 59.0% 1Y directional win rate.

* **Signal Drivers:** The regime is driven by internal volatility compression (`MU_Vol_Compression`, blended IC -0.0902, Z = +0.59) paired with macro credit lead-lag (`Macro_Credit_HYG_IEF_20d`, blended IC 0.0811, Z = +1.31) and peer relative strength (`Lead_WDC_vs_MU_5d`, Z = +0.85; `Lead_WDC_PeerMom20d`, Z = +0.82).

* **Arena Status & Whipsaw Control:** F5 outperforms standard trend F1 (Score 19.57, 1Y EV 0.177 ATR) by filtering signals through credit and peer gates. Whipsaw stability is optimal at 15 flips/year with a 15.8-day average campaign, avoiding the higher turnover of F2/F3 (21 flips/year, 11.5-day campaigns).

* **Emerging Risk & Next Test:** Negative 3Y Net EV (-0.012 ATR) signals structural decay risk over multi-year horizons, while F2 currently dissents with an `UPTREND` call. If F5's EV degrades, test re-integrating currently muted macro rates (`Macro_Rates_IEF_20d`) or volume flows (`MU_OBV_Slope20d`) as secondary confirmation gates.

## 2. Framework Governor — Daily Champion vs. Challenger Arena (Purged OOS)

| Framework | Live Call (Day) | 1Y Net EV (ATR) | 3Y Net EV (ATR) | 1Y Profit Factor | 1Y Win% | Flips/Yr | Avg Solid Block | Score |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `F5_CreditPeer_GatedChandelier` **(CHAMPION)** | `DOWNTREND` (12d) | `+0.216` | `-0.012` | `1.53` | `59.0%` | `15` | `15.8d` | `24.4` |
| `F1_Chandelier_Trend` | `DOWNTREND` (12d) | `+0.177` | `-0.040` | `1.44` | `56.7%` | `15` | `15.8d` | `19.6` |
| `F4_Adaptive_MetaEnsemble` | `NEUTRAL` (93d) | `+0.036` | `-0.092` | `1.22` | `48.3%` | `14` | `16.8d` | `6.0` |
| `F2_CrossAsset_RidgeML` | `UPTREND` (20d) | `-0.020` | `+0.038` | `1.06` | `46.5%` | `21` | `11.5d` | `4.1` |
| `F3_VolRegime_Markov` | `DOWNTREND` (12d) | `-0.117` | `-0.129` | `0.92` | `48.1%` | `21` | `11.5d` | `-10.6` |

## 3. Signal Governor — Rolling Out-of-Sample Information Coefficient (IC)

| Feature | Group | Status | Blended IC | Recent 2Y IC | Latest Z-Score |
| :--- | :--- | :--- | ---: | ---: | ---: |
| `MU_Vol_Compression` | MU Internal Structure | `ACTIVE_DRIVER` | `-0.0902` | `-0.1373` | `+0.59` |
| `Macro_Credit_HYG_IEF_20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0811` | `+0.1637` | `+1.31` |
| `Lead_MU_vs_SOXX_RS20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0519` | `+0.0764` | `+0.47` |
| `Lead_WDC_PeerMom20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0505` | `+0.1081` | `+0.82` |
| `MU_VolAdj_Mom20d` | MU Internal Structure | `ACTIVE_DRIVER` | `+0.0482` | `+0.0975` | `+0.45` |
| `Lead_WDC_vs_MU_5d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0447` | `+0.0618` | `+0.85` |
| `Lead_SOXX_Mom20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0435` | `+0.0937` | `+0.14` |
| `MU_OBV_Slope20d` | MU Internal Structure | `MUTED_DECAYED` | `+0.0351` | `+0.0703` | `-0.24` |
| `Lead_SOXX_Trend50d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `+0.0327` | `+0.0725` | `-0.51` |
| `Lead_NVDA_AIMom20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `-0.0296` | `-0.0216` | `-0.33` |
| `MU_Tactical_VWAP_Dist` | MU Internal Structure | `MUTED_DECAYED` | `+0.0269` | `+0.0599` | `-0.23` |
| `MU_VolAdj_Mom60d` | MU Internal Structure | `MUTED_DECAYED` | `-0.0173` | `-0.0557` | `-1.29` |
| `MU_MACD_Hist_Z` | MU Internal Structure | `MUTED_DECAYED` | `+0.0152` | `+0.0794` | `+0.51` |
| `Macro_Rates_IEF_20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `-0.0137` | `-0.0434` | `-0.46` |
| `MU_SMA50_Slope10d` | MU Internal Structure | `MUTED_DECAYED` | `-0.0102` | `-0.0520` | `-1.74` |
| `MU_EMA21_vs_SMA50` | MU Internal Structure | `MUTED_DECAYED` | `+0.0051` | `-0.0062` | `-0.70` |
| `MU_Donchian40_Pos` | MU Internal Structure | `MUTED_DECAYED` | `-0.0002` | `+0.0012` | `+0.00` |
