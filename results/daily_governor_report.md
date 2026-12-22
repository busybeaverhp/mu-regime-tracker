# $MU Self-Evolving v3 Daily Governor Report — 2026-12-21

**Live Regime:** `DOWNTREND` (Day `9` of Solid Block) | **$MU Close:** `$800.0` | **Live Champion:** `F1_Chandelier_Trend`
**Framework Governor Action:** `PROMOTED_OR_CONFIRMED:F1_Chandelier_Trend`
**Tactical Sizing Badge (Non-Regime-Flipping):** `Hold Solid Campaign`

## 1. Executive Synthesis (Deterministic-Fallback (gemini-3.5-flash-lite -> HTTP 503: {
  "error": {
    "code": 503,
    "message": "This model is currently experiencing high demand. Spikes in demand are usually temporary. Please try again later.",
    "status": "UNAVAILABLE"
  }
}
))

- **Active Campaign**: `F1_Chandelier_Trend` holds **DOWNTREND** (Day 9 of contiguous block) with 1Y OOS Net EV `+0.178 ATR` and Profit Factor `1.46`.
- **Leading Signal Drivers**: Signal Governor kept `6/17` features active (muting `11` low-IC indicators); strongest active drivers are `MU_Vol_Compression` (IC=-0.092, z=-0.71), `Macro_Credit_HYG_IEF_20d` (IC=+0.083, z=+0.88), `Lead_MU_vs_SOXX_RS20d` (IC=+0.050, z=+0.35).
- **Stability & Sizing**: Avg campaign length is `14.8` trading days (`16` flips/yr). Tactical sizing note: `Hold Solid Campaign`.
- **Tip**: Add a free Google AI Studio `GEMINI_API_KEY` secret in GitHub Settings -> Secrets -> Actions to enable live Gemini narrative synthesis.

## 2. Framework Governor — Daily Champion vs. Challenger Arena (Purged OOS)

| Framework | Live Call (Day) | 1Y Net EV (ATR) | 3Y Net EV (ATR) | 1Y Profit Factor | 1Y Win% | Flips/Yr | Avg Solid Block | Score |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `F1_Chandelier_Trend` **(CHAMPION)** | `DOWNTREND` (9d) | `+0.178` | `-0.043` | `1.46` | `56.7%` | `16` | `14.8d` | `19.5` |
| `F4_Adaptive_MetaEnsemble` | `NEUTRAL` (90d) | `+0.027` | `-0.086` | `1.20` | `47.9%` | `15` | `15.8d` | `5.1` |
| `F2_CrossAsset_RidgeML` | `UPTREND` (17d) | `-0.020` | `+0.045` | `1.06` | `46.5%` | `21` | `11.5d` | `4.4` |
| `F3_VolRegime_Markov` | `DOWNTREND` (9d) | `-0.116` | `-0.121` | `0.92` | `48.1%` | `22` | `11.0d` | `-10.2` |

## 3. Signal Governor — Rolling Out-of-Sample Information Coefficient (IC)

| Feature | Group | Status | Blended IC | Recent 2Y IC | Latest Z-Score |
| :--- | :--- | :--- | ---: | ---: | ---: |
| `MU_Vol_Compression` | MU Internal Structure | `ACTIVE_DRIVER` | `-0.0919` | `-0.1400` | `-0.71` |
| `Macro_Credit_HYG_IEF_20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0825` | `+0.1663` | `+0.88` |
| `Lead_MU_vs_SOXX_RS20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0499` | `+0.0729` | `+0.35` |
| `Lead_WDC_vs_MU_5d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0489` | `+0.0693` | `+1.08` |
| `Lead_WDC_PeerMom20d` | Cross-Asset Lead-Lag | `ACTIVE_DRIVER` | `+0.0477` | `+0.1032` | `+0.91` |
| `MU_VolAdj_Mom20d` | MU Internal Structure | `ACTIVE_DRIVER` | `+0.0442` | `+0.0903` | `+0.41` |
| `Lead_SOXX_Mom20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `+0.0396` | `+0.0866` | `+0.33` |
| `Lead_NVDA_AIMom20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `-0.0326` | `-0.0270` | `+0.34` |
| `MU_OBV_Slope20d` | MU Internal Structure | `MUTED_DECAYED` | `+0.0315` | `+0.0640` | `-0.09` |
| `Lead_SOXX_Trend50d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `+0.0284` | `+0.0649` | `-0.34` |
| `MU_Tactical_VWAP_Dist` | MU Internal Structure | `MUTED_DECAYED` | `+0.0240` | `+0.0545` | `+0.34` |
| `MU_VolAdj_Mom60d` | MU Internal Structure | `MUTED_DECAYED` | `-0.0208` | `-0.0619` | `-1.28` |
| `Macro_Rates_IEF_20d` | Cross-Asset Lead-Lag | `MUTED_DECAYED` | `-0.0146` | `-0.0450` | `-0.14` |
| `MU_MACD_Hist_Z` | MU Internal Structure | `MUTED_DECAYED` | `+0.0127` | `+0.0748` | `+1.19` |
| `MU_SMA50_Slope10d` | MU Internal Structure | `MUTED_DECAYED` | `-0.0125` | `-0.0559` | `-1.90` |
| `MU_Donchian40_Pos` | MU Internal Structure | `MUTED_DECAYED` | `-0.0046` | `-0.0066` | `+0.14` |
| `MU_EMA21_vs_SMA50` | MU Internal Structure | `MUTED_DECAYED` | `+0.0027` | `-0.0102` | `-0.83` |
