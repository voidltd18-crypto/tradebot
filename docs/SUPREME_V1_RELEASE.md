# TradeBot SUPREME V1 — fixed release scope
21 December 2026. The existing research branch is the release candidate.
No further versions, retrospective threshold searches or hosting redesigns
are part of the release scope. No production edits, broker orders, holdout
opening, paid plans or accounts. The current original TradeBot continues
unchanged. SUPREME is not yet an operational live-money strategy.

## Integrated shadow runtime
Use the existing V19 calendar, V21 training/scoring and V22 durable
recorder through backend.supreme.release_v1. No change to their frozen
manifest/spec, quote horizons, features, cost scenarios or thresholds.
The V21 model is trained on only the ten fixed January training dates,
with strictly prior labels and verified receipts. It can freeze once
between Jan 15 21:00 UK and the first test checkpoint Jan 19 15:05 UK.
Insufficient evidence freezes an explicit unavailable model; no later
test fitting. The first test entry invocation attempts the freeze if
necessary, but a slow start can miss the slot; preparing once beforehand
is preferable. Training slots are observation-only (no fitted score).

Every V22 decision commit now also saves its immutable pre-entry score
envelope under release_v1_shadow. All ten candidates, missing features,
top-one and fixed >0.5pp stress candidate are recorded. The quote
forecast already reflects bid/ask; the residual 0.2/0.5pp are estimated
costs, not actual fees. Abstain on unavailable model/incomplete inputs/
nonpositive stress forecast. No execution path exists. The shadow
candidate's exit reference remains 31 minutes after checkpoint; dynamic
exit V12 was evaluated but did not show a portfolio improvement and is
not promoted. The existing portfolio/risk modules remain research-only.

The final evaluation distinguishes the original frozen offline replay
from what was actually recorded BEFORE entry. A missing shadow decision
or outcome remains missing; a model score is never a real fill, P&L or
broker fee. Neither report is promotion eligibility. The Jan test
contains at most 45 top-one slots across nine dates, below the existing
15-day / 50-opportunity independent screen, so cannot on its own
establish live-money readiness. No moving the calendar or unlocking
November–December to manufacture a pass.

## Commands on an existing authorized isolated cloud runner
Use the existing SUPREME_RESEARCH_DATABASE_URL (not production DSN),
APCA_API_KEY_ID and APCA_API_SECRET_KEY, with existing SIP entitlement.
Do not share secret values. Schema: release_v1_schema.sql in isolated
supreme_research. Same dependencies and split-phase approach as V22.

* `python -m backend.supreme.release_v1 --status` — read-only JSON
  suitable for an isolated dashboard, aggregate counts only.
* `python -m backend.supreme.release_v1 --scheduled` — call at planned
  UTC phase startup, as in V22. No requests outside frozen windows.
* `python -m backend.supreme.release_v1 --prepare-model` — once during
  fixed freeze window; no provider requests.
* `python -m backend.supreme.release_v1 --evaluate` — after Jan 29
  close; offline and genuine pre-entry shadow metrics separately.

No cloud scheduler has been installed. Vercel Hobby confirmed, Render
cron costs money, and no free isolated timing/quotas have been verified.
The user requires cloud-only operation; do not use the optional Windows
fallback. Existing Vercel preview builds can occur on research-branch
pushes; never promote preview to production. Runtime-to-Neon/SIP
credentials, latency and entitlement remain unverified from an isolated
cloud host. No actual January data yet. This is the integrated release
candidate, not a claim that validation or operation is complete.

## Essential acceptance criteria
1. Safe isolated cloud process writes real timestamped receipts, before
   entry, without affecting production or incurring unauthorized charges.
2. Verified model and logged shadow outcomes; sufficient fresh evidence
   passes existing after-cost, data quality, concentration and portfolio
   gates. The May–October V20 top-one average was -0.2512% at estimated
   0.2pp costs; the normalized challenger also failed. This is not a
   production return or forecast.
3. Independent validation passes and human makes the final deployment
   decision; establish ownership/fees/execution recovery and manual
   position protections before any real-money execution.
No synthetic rows imported into research evidence; tests are local.
