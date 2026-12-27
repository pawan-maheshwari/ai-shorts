# Order-flow engine — side by side with the existing setups

245 sessions, 18,545 existing signals, 4,992 flow signals, 0 recorded depth days. Unseen months from 2026-03. Costs 0.1% a round trip, 2R target, stops ≥ 0.8%. 34 tests deflated together. Flow readings used as filters: flow_with, vpin_calm, absorb_with.

         kind                     name    n    net  gross  cost  dsr   status
     existing               1ST-CANDLE 1778 -0.078  0.020 0.098 0.00    paper
     existing                 GAP-FADE  562 -0.012  0.076 0.087 0.01    paper
     existing                   GAP-GO  692 -0.149 -0.065 0.084 0.00    paper
     existing                 HOUR-BRK 4732 -0.065  0.008 0.073 0.00    paper
     existing                      ORB 5176 -0.074  0.009 0.082 0.00    paper
     existing                  REL-STR 1846 -0.065  0.004 0.069 0.00    paper
     existing                    TREND  597 -0.064  0.035 0.099 0.00    paper
         flow      Absorption reversal  888 -0.125 -0.000 0.125 0.00    paper
         flow        Intent divergence  500 -0.185 -0.061 0.124 0.00    paper
         flow       Calm flow momentum 2627 -0.087  0.037 0.125 0.00    paper
existing+flow   1ST-CANDLE + flow_with  689 -0.094  0.004 0.097 0.00    paper
existing+flow   1ST-CANDLE + vpin_calm  870 -0.081  0.015 0.096 0.00    paper
existing+flow 1ST-CANDLE + absorb_with 1778 -0.078  0.020 0.098 0.00    paper
existing+flow     GAP-FADE + flow_with  562 -0.012  0.076 0.087 0.01    paper
existing+flow     GAP-FADE + vpin_calm  562 -0.012  0.076 0.087 0.01    paper
existing+flow   GAP-FADE + absorb_with  562 -0.012  0.076 0.087 0.01    paper
existing+flow       GAP-GO + flow_with  691 -0.147 -0.063 0.084 0.00    paper
existing+flow       GAP-GO + vpin_calm  692 -0.149 -0.065 0.084 0.00    paper
existing+flow     GAP-GO + absorb_with  692 -0.149 -0.065 0.084 0.00    paper
existing+flow     HOUR-BRK + flow_with 3747 -0.070  0.002 0.072 0.00    paper
existing+flow     HOUR-BRK + vpin_calm 2585 -0.075 -0.004 0.071 0.00    paper
existing+flow   HOUR-BRK + absorb_with 3028 -0.075 -0.002 0.073 0.00    paper
existing+flow          ORB + flow_with 3619 -0.067  0.013 0.081 0.00    paper
existing+flow          ORB + vpin_calm 2895 -0.092 -0.008 0.084 0.00    paper
existing+flow        ORB + absorb_with 3148 -0.089 -0.006 0.083 0.00    paper
existing+flow      REL-STR + flow_with  663 -0.099 -0.031 0.067 0.00    paper
existing+flow      REL-STR + vpin_calm 1443 -0.055  0.014 0.069 0.00    paper
existing+flow    REL-STR + absorb_with 1846 -0.065  0.004 0.069 0.00    paper
existing+flow        TREND + flow_with  530 -0.067  0.032 0.099 0.00    paper
existing+flow        TREND + vpin_calm  320 -0.159 -0.061 0.098 0.00    paper
existing+flow      TREND + absorb_with  597 -0.064  0.035 0.099 0.00    paper
        depth            Book pressure    0    NaN    NaN   NaN  NaN research
        depth    Hidden buyer / seller    0    NaN    NaN   NaN  NaN research
        depth         Liquidity vacuum    0    NaN    NaN   NaN  NaN research

Passed the proof: 0 of 34.

