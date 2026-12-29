import { useEffect, useState } from "react";
import { Card } from "./Card";
import { gbp } from "../lib/format";
import { parseRecoveryGoal, recoveryGoalFromHash, recoveryProgress, RECOVERY_GOAL_STORAGE_KEY } from "../lib/recoveryGoal.mjs";
import type { AnyObj } from "../lib/types";

function savedTarget(): number | null {
  const linked = recoveryGoalFromHash(window.location.hash);
  if (linked !== null) return linked;
  try { return parseRecoveryGoal(localStorage.getItem(RECOVERY_GOAL_STORAGE_KEY)); } catch { return null; }
}

export function RecoveryGoalCard({portfolioView}: {portfolioView?: AnyObj}) {
  const [target, setTarget] = useState<number | null>(savedTarget);
  const [draft, setDraft] = useState(() => target === null ? "" : String(target));
  const [editing, setEditing] = useState(target === null);
  const [persisted, setPersisted] = useState(true);
  const [error, setError] = useState("");
  const progress = recoveryProgress(portfolioView, target);

  function saveGoal(value: number) {
    setTarget(value);
    setDraft(String(value));
    setEditing(false);
    setError("");
    try {
      localStorage.setItem(RECOVERY_GOAL_STORAGE_KEY, String(value));
      setPersisted(true);
      if (recoveryGoalFromHash(window.location.hash) !== null) {
        window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
      }
    } catch { setPersisted(false); }
  }

  useEffect(() => {
    const linked = () => {
      const value = recoveryGoalFromHash(window.location.hash);
      if (value !== null) saveGoal(value);
    };
    linked();
    window.addEventListener("hashchange", linked);
    return () => window.removeEventListener("hashchange", linked);
  }, []);

  const verified = progress.equity !== null;
  const checkedAt = portfolioView?.checkedAt;
  const checkTime = checkedAt && Number.isFinite(Date.parse(checkedAt))
    ? new Date(checkedAt).toLocaleTimeString("en-GB", {timeZone:"Europe/London"}) : null;
  return <Card wide className="recovery-goal-card">
    <div className="recovery-goal-head">
      <div><h2>Recovery Target</h2><p className="muted">Track total account equity against your personal GBP milestone.</p></div>
      {target !== null && !editing && <button type="button" className="ghost" onClick={() => {setDraft(String(target));setEditing(true);}}>Edit target</button>}
    </div>
    {editing && <form className="recovery-goal-form" onSubmit={event => {
      event.preventDefault();
      const value = parseRecoveryGoal(draft);
      if (value === null) {setError("Enter a positive amount in pounds, up to two decimal places.");return;}
      saveGoal(value);
    }}>
      <label htmlFor="recovery-goal-input">Target equity (£)</label>
      <div className="recovery-goal-input-row">
        <input id="recovery-goal-input" type="number" min=".01" max="999999999.99" step=".01" inputMode="decimal" value={draft} onChange={event => setDraft(event.target.value)} required />
        <button type="submit">Save target</button>
        {target !== null && <button type="button" className="ghost" onClick={() => {setEditing(false);setError("");}}>Cancel</button>}
      </div>
      {error && <p role="alert" className="loss">{error}</p>}
    </form>}
    {target !== null && <>
      <div className="recovery-goal-values">
        <div><span>Current equity</span><strong>{verified ? gbp(progress.equity) : "—"}</strong></div>
        <div><span>Recovery target</span><strong>{gbp(target)}</strong></div>
        <div><span>{progress.reached ? "Above target" : "Still to recover"}</span><strong className={progress.reached ? "gain" : ""}>{verified ? gbp(progress.reached ? progress.exceeded : progress.remaining) : "—"}</strong></div>
        <div><span>Growth still needed</span><strong>{progress.growthRequired === null ? "—" : progress.growthRequired.toFixed(1) + "%"}</strong></div>
      </div>
      <div className="recovery-goal-progress-label">
        <span>{!verified ? "Waiting for verified GBP equity" : progress.reached ? "Target reached" : "Progress towards target"}</span>
        <b className={progress.reached ? "gain" : ""}>{verified ? progress.percent.toFixed(1) + "%" : "—"}</b>
      </div>
      {verified ? <div className="recovery-goal-track" role="progressbar" aria-label="Account equity as a percentage of recovery target" aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress.barPercent} aria-valuetext={progress.percent.toFixed(1)+"% of target"}><div style={{width:progress.barPercent+"%"}}/></div>
        : <div className="recovery-goal-track" aria-hidden="true" />}
      <p className="muted recovery-goal-note">{verified && checkTime ? "Broker equity checked "+checkTime+" UK. " : "Progress is unavailable until broker equity and GBP conversion are verified. "}Includes open holdings, cash and currency movements; deposits and withdrawals affect it too. This is an equity milestone, not realised trading profit.</p>
    </>}
    <small className="muted">{persisted ? "Target saved in this browser only. Does not affect buying or selling." : "Browser storage unavailable. The target may not survive a refresh."}</small>
  </Card>;
}
