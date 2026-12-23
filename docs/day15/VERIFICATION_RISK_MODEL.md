# Verification risk model

Source: `ava_graph/planning/risk.py`. Output schema `ava-vplan-risk/1.0`.

Each affected module gets a score that is the sum of listed factors; level high >= 6, medium >= 3, low otherwise. Tests and objectives take the highest score of the modules they reach. Every row lists its factors with kind, points, detail and evidence, plus missing information, contradictory evidence and a recommended action.

Policy comes first: mandatory tests are chosen by `select.py` rules, not by this score, and a low score never removes one.

The Day 8 graph risk (`campaign.risk.assess`) is added as factor D8 when a graph is passed (`risk.assess(..., graph=g)`), so the two models do not diverge silently.

The weights are a stated policy, not a fitted model. Scores order work; they are not probabilities (see `RISK_MODEL_CALIBRATION_AND_LIMITATIONS.md`).

Example (from the unit tests, ctrl FSM change): mc_ctrl C1 state_machine +3, O1 critical objective +2, M3 no history +1 → 6 high; mc_top D1 +1, O1 +2, M3 +1 → 4 medium. These numbers come from the code, not from this page; the page shows the shape of the output.
