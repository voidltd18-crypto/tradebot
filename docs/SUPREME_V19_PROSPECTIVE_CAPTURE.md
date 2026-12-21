# V19 — prospective evidence capture (prepared, not executed)

V18 failed development gates. Do not tune on the sealed Nov–Dec holdout,
nor treat another retrospective model as independent validation.

A research-only January 2027 pilot has been frozen separately to gather
new, receipt-timestamped inputs and quote references. The calendar is
derived from the NYSE published holidays and hours (checked 2026-12-21):
https://www.nyse.com/trade/hours-calendars. January 1 and 18 are closed;
19 weekday sessions, five fixed 10:05–14:05 NY checkpoints, ten stocks per
checkpoint = 950 planned decision records. SPY/QQQ supply benchmark features.
Unexpected calendar changes must be documented as missed/partial, not
silently filled from historical data. The pilot is fresh development
evidence, NOT final independent validation and NOT a strategy deployment.

Manifest SHA-256:
9ce9f55dc03ab7f4faf43e121b192751a67abf6a5112bc6a6d4a9849711a7245
Recorder SHA-256:
bff733570fa36387115a90c49e0a71e33a61d708723a2e5fd7f03484030d7215

Market-data endpoints verified against Alpaca documentation:
https://docs.alpaca.markets/us/reference/stocklatestquotes-1
https://docs.alpaca.markets/us/reference/stockbars
Use existing SIP entitlement only; historical SIP success does not prove
latest SIP entitlement. No IEX or delayed-SIP fallback. No new paid plan.
Only the market-data GET routes for bars and latest quotes are allowed.
Four bounded requests per slot, up to 20 per day; no order, account,
database, service or deployment action. No data requests now.

## Run in existing authorized isolated research environment

From a checkout of the research branch, not production:
```sh
python -m backend.supreme.prospective_capture_v19 --check-plan
python -m backend.supreme.prospective_capture_v19 --day 2027-01-04 --output /path/to/private/research
python -m backend.supreme.prospective_capture_v19 --audit --output /path/to/private/research
```
The capture command is valid only on its actual frozen January date,
with existing credentials, and only in the fixed timed windows. Do not
run before 2027. Run day-by-day in an authorized environment with durable
private storage and a synchronized clock; no autonomous scheduling or
new infrastructure has been created. If the process stops, missed or
partial slots stay missing, never recaptured after the event. The
audit checks immutable receipts, rebuilds decision features and identities,
validates commit chronology and rebuilds labels, then explicitly counts
complete, partial, missing and future slots.

Capture raw market-data receipt first, observe actual local wall-clock
arrival (not a fabricated historical availability timestamp), build
completed-bar features using exact windows, validate predecision quote
freshness, write decisions and a separate commit record before the entry
target. Labels use entry ask and exit bid with five-second freshness
and bounded horizon. Missing features use a deterministic absence marker
rather than hashing a late price into a decision. Raw receipts and
results are not committed to GitHub. Hashes establish integrity and
reproducibility, not independent provider authenticity or clock accuracy.
There is no executable fill, capacity, impact or actual-cost validation.

No live capture yet; synthetic tests only. A future pilot run is the
remaining data dependency. No promotion until adequate evidence and
frozen prospective evaluation subsequently pass separately from this
capture pilot. Do not open November–December until eligible.
