# SUPREME V22 — isolated durable recorder
21 December 2026. Implementation only, no hosting activation. V19 calendar and V21
evaluation are unchanged (95 slots, 950 stock references, 190 entry/exit phases).
November–December remains sealed. No trading endpoints, actual fills, actual fees,
or permission to open the holdout. No new plans or accounts.

## Design
Each slot has an entry phase and a separately scheduled exit phase. The first
process atomically inserts a unique claim into isolated Neon; concurrent or
restarted invocations cannot acquire an already attempted phase. Each raw receipt
is persisted separately with SHA-256 and database server receipt time. Decision
and commit must be acknowledged before the entry quote request. Exit requires
the entire committed entry evidence, and has its own one-time claim. If a
process fails after a claim, that phase stays incomplete, even if no response
survived. No historical repair, no repeat requests and no simulated substitutes.
This is intentionally fail-closed (at-most-once attempts, not guaranteed delivery).
Later phases/slots can continue even if a host restarted. Audit reconstructs V21
input locally from the database for the frozen slot set only. Temporary replay
files are not the source of truth. Missing, partial and unresolved evidence stays
visible. Server and local receipt timestamps offer integrity checks, not an
independent provider attestation. Quote references are not actual fills.

Schema: backend/supreme/prospective_v22_schema.sql. All new tables are inside
supreme_research; existing production and research tables are not altered.
Code verifies database name and exact preregistered V21 spec before writes.
Use the existing dedicated research DB DSN, not DATABASE_URL. Use a credential
restricted to this database and needed tables wherever available; do not put
credentials in GitHub. Existing Alpaca SIP credentials only, no paid fallback.
The runtime needs Python 3.11+ and psycopg[binary] 3.x, neither installed nor
changed on production. Example on an authorized isolated host:
```sh
python -m pip install "psycopg[binary]>=3.2,<4"
python -m backend.supreme.prospective_capture_v22 --plan
python -m backend.supreme.prospective_capture_v22 --scheduled
# Audit after collection begins; final evaluation only after Jan 29 close.
python -m backend.supreme.prospective_capture_v22 --audit
python -m backend.supreme.prospective_capture_v22 --evaluate
```
Provide SUPREME_RESEARCH_DATABASE_URL, APCA_API_KEY_ID and APCA_API_SECRET_KEY
as existing private runtime environment variables. No secret values are printed.

## Scheduling proposal, NOT installed
Cron UTC `3,34 15-19 * 1 1-5` (January only; calendar guard skips holidays and other
years; entry checkpoint :05 and exit :36 UTC hour). Two-minute startup window,
entry phase ends around :06, exit phase ends around :36. A late start does not
query market data. Up to 20 market-data GETs per session, unchanged from V19.
No root render.yaml, vercel.json or GitHub workflow was added so a normal
production deployment cannot accidentally activate the recorder.

Render: old V2 readonly and 5-minute cron are suspended, on an unrelated
branch with no disk. Do not resume them: cron has a minimum monthly charge and
compute charges, and existing free preview/production services are not isolated
SUPREME runners. Render docs: https://render.com/docs/cronjobs.
Vercel: account lists four projects incl. tradebot, no isolated SUPREME project.
Team plan/billing allowance not returned by connector. Legacy Hobby cron
within-hour scheduling and beta Hobby Schedules 15-minute jitter are too coarse.
Pro per-minute scheduling could be considered only if already entitled AND costs,
isolation, function duration/runtime and measured timing verified. Not enabled.
https://vercel.com/docs/schedules/cron-jobs/usage-and-pricing
https://vercel.com/docs/schedules/limits
GitHub scheduled workflows run on default branch and can be delayed/dropped;
no activation on production/default branch.
https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule

No zero-additional-charge, isolated, sufficiently precise scheduler was verified.
Alternative is an existing always-on authorized host with its own local cron,
without new cloud charges. The V22 CLI can use this host directly, but neither
credentials nor latest SIP entitlement nor runtime-to-Neon connectivity have
been verified from such a host. No real future observations or performance yet.
