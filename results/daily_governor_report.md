# $MU Self-Evolving v3 Daily Governor Report — 2026-12-28

**Live Regime:** `DOWNTREND` (Day `13` of Solid Block) | **$MU Close:** `$746.26` | **Live Champion:** `F5_CreditPeer_GatedChandelier`
**Framework Governor Action:** `PROMOTED_OR_CONFIRMED:F5_CreditPeer_GatedChandelier`
**Tactical Sizing Badge (Non-Regime-Flipping):** `Hold Solid Campaign`

## 1. Executive Synthesis (Gemini API (gemini-3.6-flash))

* **Call & Expected Edge:** Champion framework `F5_CreditPeer_GatedChandelier` re-confirms a **DOWNTREND** regime for $MU ($746.26) on campaign day 13 ("Hold Solid Campaign"). F5 generates a market-leading 1Y Net EV of 0.208 ATR, a 58.7% directional win rate, and a 1.50 Profit Factor.
* **Signal Drivers:** The call is propelled by internal structure driver `MU_Vol_Compression` (blended IC -0.0929, Z=0.69), reinforced by cross-asset lead-lag signals `Macro_Credit_HYG_IEF_20d` (blended IC 0.0778, Z=0.72) and `Lead_WDC_vs_MU_5d` (blended IC 0.0445, Z=0.76).
* **Arena Status & Stability:** F5 leads the tournament with a score of 23.50, outperforming F1 (18.73) and F4 (5.88). It demonstrates strong whipsaw stability with only 15 flips/year and a solid 15.8-day average campaign duration.
* **Emerging Risks & Future Testing:** F5 displays long-term regime decay with a negative 3Y Net EV (-0.012 ATR). If the short-term edge compresses, test incorporating features from `F2_CrossAsset_RidgeML` (the only framework with positive 3Y Net EV at 0.036 ATR) or un-muting trend features like `MU_Donchian40_Pos` and `MU_EMA21_vs_SMA50`.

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
| `MU_Vol_Compression` | MU Internal Structure | `ACTIVE_DRIVER` | `-0.0929` | `-0.1419` | `+0.69` |
| `Macro_Credit_HYG_IEF_20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0778` | `+0.1580` | `+0.72` |
| `Lead_MU_vs_SOXX_RS20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0505` | `+0.0741` | `+0.07` |
| `Lead_WDC_PeerMom20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0500` | `+0.1075` | `+0.50` |
| `MU_VolAdj_Mom20d` | MU Internal Structure | `ACTIVE_DRIVER` | `+0.0479` | `+0.0972` | `+0.08` |
| `Lead_WDC_vs_MU_5d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0445` | `+0.0614` | `+0.76` |
| `Lead_SOXX_Mom20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0437` | `+0.0943` | `-0.05` |
| `MU_OBV_Slope20d` | MU Internal Structure | `MUTED_DECAYED` | `+0.0337` | `+0.0680` | `-0.55` |
| `Lead_SOXX_Trend50d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `+0.0321` | `+0.0717` | `-0.43` |
| `Lead_NVDA_AIMom20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `-0.0300` | `-0.0223` | `-0.37` |
| `MU_Tactical_VWAP_Dist` | MU Internal Structure | `MUTED_DECAYED` | `+0.0267` | `+0.0598` | `-0.44` |
| `MU_VolAdj_Mom60d` | MU Internal Structure | `MUTED_DECAYED` | `-0.0183` | `-0.0571` | `-1.33` |
| `MU_MACD_Hist_Z` | MU Internal Structure | `MUTED_DECAYED` | `+0.0161` | `+0.0812` | `+0.26` |
| `MU_SMA50_Slope10d` | MU Internal Structure | `MUTED_DECAYED` | `-0.0123` | `-0.0555` | `-1.68` |
| `Macro_Rates_IEF_20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `-0.0116` | `-0.0399` | `-0.15` |
| `MU_EMA21_vs_SMA50` | MU Internal Structure | `MUTED_DECAYED` | `+0.0035` | `-0.0087` | `-0.67` |
| `MU_Donchian40_Pos` | MU Internal Structure | `MUTED_DECAYED` | `-0.0006` | `+0.0008` | `+0.11` |
