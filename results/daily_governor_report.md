# $MU Self-Evolving v3 Daily Governor Report — 2026-12-29

**Live Regime:** `DOWNTREND` (Day `14` of Solid Block) | **$MU Close:** `$712.35` | **Live Champion:** `F5_CreditPeer_GatedChandelier`
**Framework Governor Action:** `PROMOTED_OR_CONFIRMED:F5_CreditPeer_GatedChandelier`
**Tactical Sizing Badge (Non-Regime-Flipping):** `Hold Solid Campaign`

## 1. Executive Synthesis (Gemini API (gemini-3.5-flash-lite))

* **Champion Call & Campaign Edge:** Framework `F5_CreditPeer_GatedChandelier` maintains the DOWNTREND call on MU close $712.35 at campaign day 14, supported by a solid tactical sizing note. It delivers a 1-year net EV of 0.201 ATR, a 1.48 profit factor, and a 58.4% directional win rate.
* **Signal Drivers:** The active governor suite is driven by cross-asset lead-lag metrics—specifically `Macro_Credit_HYG_IEF_20d` (recent 2-year IC: 0.1522, latest z: 0.88) and `Lead_WDC_vs_MU_5d` (recent IC: 0.0621, latest z: 0.89)—coupled with internal structure via `MU_Vol_Compression` (blended IC: -0.0957, latest z: 0.74).
* **Framework Arena Status:** `F5` leads the arena with a tournament score of 22.65, outperforming baseline `F1` (score: 17.9). The Champion achieves this via superior 1-year efficiency while maintaining stability, logging 15 whipsaw flips and an average campaign duration of 15.8 days.
* **Emerging Risk & Next Feature:** Downside risk centers on short-term cross-asset divergences (e.g., `Lead_WDC_PeerMom20d` z-score dropping to 0.01). If edge narrows, we should test integrating deeper multi-timeframe credit spread momentum interactions to refine gating sensitivity.

## 2. Framework Governor — Daily Champion vs. Challenger Arena (Purged OOS)

| Framework | Live Call (Day) | 1Y Net EV (ATR) | 3Y Net EV (ATR) | 1Y Profit Factor | 1Y Win% | Flips/Yr | Avg Solid Block | Score |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `F5_CreditPeer_GatedChandelier` **(CHAMPION)** | `DOWNTREND` (14d) | `+0.201` | `-0.013` | `1.48` | `58.4%` | `15` | `15.8d` | `22.6` |
| `F1_Chandelier_Trend` | `DOWNTREND` (14d) | `+0.161` | `-0.041` | `1.40` | `56.0%` | `15` | `15.8d` | `17.9` |
| `F4_Adaptive_MetaEnsemble` | `NEUTRAL` (95d) | `+0.039` | `-0.096` | `1.22` | `48.3%` | `13` | `18.0d` | `6.3` |
| `F2_CrossAsset_RidgeML` | `UPTREND` (22d) | `-0.030` | `+0.036` | `1.05` | `46.2%` | `22` | `11.0d` | `3.1` |
| `F3_VolRegime_Markov` | `DOWNTREND` (14d) | `-0.133` | `-0.134` | `0.90` | `47.6%` | `21` | `11.5d` | `-12.1` |

## 3. Signal Governor — Rolling Out-of-Sample Information Coefficient (IC)

| Feature | Group | Status | Blended IC | Recent 2Y IC | Latest Z-Score |
| :--- | :--- | :--- | ---: | ---: | ---: |
| `MU_Vol_Compression` | MU Internal Structure | `ACTIVE_DRIVER` | `-0.0957` | `-0.1465` | `+0.74` |
| `Macro_Credit_HYG_IEF_20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0744` | `+0.1522` | `+0.88` |
| `Lead_WDC_PeerMom20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0495` | `+0.1067` | `+0.01` |
| `Lead_MU_vs_SOXX_RS20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0485` | `+0.0708` | `-0.41` |
| `MU_VolAdj_Mom20d` | MU Internal Structure | `ACTIVE_DRIVER` | `+0.0471` | `+0.0960` | `-0.36` |
| `Lead_WDC_vs_MU_5d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0451` | `+0.0621` | `+0.89` |
| `Lead_SOXX_Mom20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0438` | `+0.0946` | `-0.26` |
| `MU_OBV_Slope20d` | MU Internal Structure | `MUTED_DECAYED` | `+0.0319` | `+0.0651` | `-0.98` |
| `Lead_SOXX_Trend50d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `+0.0314` | `+0.0710` | `-0.54` |
| `Lead_NVDA_AIMom20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `-0.0310` | `-0.0238` | `-0.51` |
| `MU_Tactical_VWAP_Dist` | MU Internal Structure | `MUTED_DECAYED` | `+0.0263` | `+0.0593` | `-0.84` |
| `MU_VolAdj_Mom60d` | MU Internal Structure | `MUTED_DECAYED` | `-0.0193` | `-0.0587` | `-1.34` |
| `MU_MACD_Hist_Z` | MU Internal Structure | `MUTED_DECAYED` | `+0.0168` | `+0.0825` | `-0.08` |
| `MU_SMA50_Slope10d` | MU Internal Structure | `MUTED_DECAYED` | `-0.0145` | `-0.0590` | `-1.61` |
| `Macro_Rates_IEF_20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `-0.0091` | `-0.0355` | `-0.29` |
| `MU_EMA21_vs_SMA50` | MU Internal Structure | `MUTED_DECAYED` | `+0.0021` | `-0.0108` | `-0.68` |
| `MU_Donchian40_Pos` | MU Internal Structure | `MUTED_DECAYED` | `-0.0009` | `+0.0006` | `-0.04` |
