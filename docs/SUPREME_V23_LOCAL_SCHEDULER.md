# SUPREME V23 — existing-computer fallback (not installed)
21 December 2026. Confirmed Vercel account is Hobby in its signed-in
dashboard. Existing V22 research branch commits also generated a Vercel
preview automatically; production was not promoted. No settings changed.
Hobby scheduled jobs have 15-minute jitter on Schedules (legacy cron
can be late by an hour); Vercel Workflows have included usage but wake
timing and shared quota/production impact remain unverified. Render free
services spin down when idle and free hours are workspace-shared; Render
cron costs money. Do not activate either cloud option on present evidence.
No new charge, account, cloud runner, or subscription authorized.

## Existing Windows computer alternative
If a Windows computer can be awake with a working network during the five
US market-hour checkpoints, it can act as the isolated scheduler. V23 is
an automatic **foreground** runner, not an installed system service. It
starts a fresh child V22 process for each of the 190 predeclared phases,
selects the unchanged 2-minute capture windows, waits until the next
phase, skips missed windows, and exits after Jan 29. Restarts never
repair missed windows; Neon claims enforce at-most-once attempts. No
actual performance, execution, or profitability verified. No orders.

In a private separate checkout of the GitHub research branch,
run PowerShell from its root. Python 3.11+ must already be installed.
First run the preflight (it creates a separate local virtual environment
and installs the two well-known runtime packages):
```powershell
.\scripts\start_supreme_local_v23.ps1 -InstallDependencies
```
Provide existing Neon isolated research DSN and existing Alpaca key/secret
in hidden local prompts if not already configured in the process.
Never paste into chat or save to GitHub. Preflight performs only isolated
DB plan/schema/clock checks; latest SIP access is not exercised in December.
The secret values are held in the process environment for the child,
not written to disk; injected variables are cleared in finally. This
requires a trusted computer and user session. If no Python, install it
from python.org under the existing user's control. No new provider account.

On Jan 4, before **15:03:20 UK time**, in the same private checkout:
```powershell
.\scripts\start_supreme_local_v23.ps1 -Run
```
Keep the window open and computer awake during checkpoints 15:03–19:37
UK on the 19 frozen trading days. It can sleep between days if the process
is retained; if restarted, run again (expired windows skip). If offline or
asleep at a checkpoint, missing evidence remains missing. No automated
Windows startup task or wake settings were installed. No credentials are
copied from production or saved. The Python scheduling tests use a fake
clock and fake child process; PowerShell was reviewed but not run/tested
on Windows. The machine, existing credentials, network, DSN, and timing
must pass local preflight before relying on it. Independent validation
and deployment remain locked. V22 audit and final V21 protocol unchanged.
