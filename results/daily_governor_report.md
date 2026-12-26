# $MU Self-Evolving v3 Daily Governor Report — 2026-12-25

**Live Regime:** `DOWNTREND` (Day `13` of Solid Block) | **$MU Close:** `$760.19` | **Live Champion:** `F5_CreditPeer_GatedChandelier`
**Framework Governor Action:** `PROMOTED_OR_CONFIRMED:F5_CreditPeer_GatedChandelier`
**Tactical Sizing Badge (Non-Regime-Flipping):** `Hold Solid Campaign`

## 1. Executive Synthesis (Gemini API (gemini-3.5-flash-lite))

* **Champion Call & Edge:** Framework `F5_CreditPeer_GatedChandelier` maintains a Downtrend call on $MU ($760.19) at Campaign Day 13. It holds a tournament score of 23.5, 1-year net EV of 0.208 ATR, a profit factor of 1.5, and a 58.7% directional win rate.
* **Driver Telemetry:** The campaign is driven by internal volatility contraction (`MU_Vol_Compression`, blended IC -0.0929, latest Z 0.71) coupled with cross-asset credit and peer confirmation, notably `Macro_Credit_HYG_IEF_20d` (blended IC 0.0778, latest Z 0.81) and `Lead_WDC_PeerMom20d` (blended IC 0.05).
* **Framework Arena Status:** `F5` leads `F1_Chandelier_Trend` (score 18.73) by effectively integrating credit peer overlays. It balances stability with responsiveness, holding a controlled 15 1-year whipsaw flips and an average campaign duration of 15.8 days.
* **Emerging Risk & Next Steps:** 3-year net EV across models remains negative (-0.012 for F5), exposing structural regime-shift vulnerability. If edge narrows, test a Challenger incorporating non-linear interactions between `Lead_MU_vs_SOXX_RS20d` and short-term liquidity flow.

## 2. Framework Governor — Daily Champion vs. Challenger Arena (Purged OOS)

| Framework | Live Call (Day) | 1Y Net EV (ATR) | 3Y Net EV (ATR) | 1Y Profit Factor | 1Y Win% | Flips/Yr | Avg Solid Block | Score |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `F5_CreditPeer_GatedChandelier` **(CHAMPION)** | `DOWNTREND` (13d) | `+0.208` | `-0.012` | `1.50` | `58.7%` | `15` | `15.8d` | `23.5` |
| `F1_Chandelier_Trend` | `DOWNTREND` (13d) | `+0.169` | `-0.041` | `1.42` | `56.4%` | `15` | `15.8d` | `18.7` |
| `F4_Adaptive_MetaEnsemble` | `NEUTRAL` (94d) | `+0.036` | `-0.094` | `1.22` | `48.3%` | `14` | `16.8d` | `5.9` |
| `F2_CrossAsset_RidgeML` | `UPTREND` (21d) | `-0.027` | `+0.036` | `1.05` | `46.2%` | `21` | `11.5d` | `3.4` |
| `F3_VolRegime_Markov` | `DOWNTREND` (13d) | `-0.125` | `-0.132` | `0.91` | `47.9%` | `21` | `11.5d` | `-11.3` |

## 3. Signal Governor — Rolling Out-of-Sample Information Coefficient (IC)

| Feature | Group | Status | Blended IC | Recent 2Y IC | Latest Z-Score |
| :--- | :--- | :--- | ---: | ---: | ---: |
| `MU_Vol_Compression` | MU Internal Structure | `ACTIVE_DRIVER` | `-0.0929` | `-0.1419` | `+0.71` |
| `Macro_Credit_HYG_IEF_20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0778` | `+0.1580` | `+0.81` |
| `Lead_MU_vs_SOXX_RS20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0505` | `+0.0741` | `+0.26` |
| `Lead_WDC_PeerMom20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0500` | `+0.1075` | `+0.52` |
| `MU_VolAdj_Mom20d` | MU Internal Structure | `ACTIVE_DRIVER` | `+0.0479` | `+0.0972` | `+0.16` |
| `Lead_WDC_vs_MU_5d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0445` | `+0.0614` | `+0.60` |
| `Lead_SOXX_Mom20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0437` | `+0.0943` | `-0.07` |
| `MU_OBV_Slope20d` | MU Internal Structure | `MUTED_DECAYED` | `+0.0337` | `+0.0680` | `-0.40` |
| `Lead_SOXX_Trend50d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `+0.0321` | `+0.0717` | `-0.47` |
| `Lead_NVDA_AIMom20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `-0.0300` | `-0.0223` | `-0.38` |
| `MU_Tactical_VWAP_Dist` | MU Internal Structure | `MUTED_DECAYED` | `+0.0267` | `+0.0598` | `-0.29` |
| `MU_VolAdj_Mom60d` | MU Internal Structure | `MUTED_DECAYED` | `-0.0183` | `-0.0571` | `-1.31` |
| `MU_MACD_Hist_Z` | MU Internal Structure | `MUTED_DECAYED` | `+0.0161` | `+0.0812` | `+0.35` |
| `MU_SMA50_Slope10d` | MU Internal Structure | `MUTED_DECAYED` | `-0.0123` | `-0.0555` | `-1.72` |
| `Macro_Rates_IEF_20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `-0.0116` | `-0.0399` | `-0.14` |
| `MU_EMA21_vs_SMA50` | MU Internal Structure | `MUTED_DECAYED` | `+0.0035` | `-0.0087` | `-0.66` |
| `MU_Donchian40_Pos` | MU Internal Structure | `MUTED_DECAYED` | `-0.0006` | `+0.0008` | `+0.18` |
