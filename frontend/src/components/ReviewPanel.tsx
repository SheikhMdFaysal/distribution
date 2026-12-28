"use client";

/**
 * Judge review queue + calibration (Phase 4).
 * Human decides disagreements; decisions become calibration labels.
 * Admin API key kept only in component state, never stored.
 */
import { useCallback, useEffect, useState } from "react";
import {
  api,
  type JudgeCalibration,
  type JudgeStatus,
  type ReviewItemRecord,
} from "@/lib/api";

function pct(value: number | null): string {
  return value === null ? "no data" : `${Math.round(value * 100)}%`;
}

export function ReviewPanel() {
  const [reviews, setReviews] = useState<ReviewItemRecord[]>([]);
  const [calibration, setCalibration] = useState<JudgeCalibration | null>(
    null,
  );
  const [judge, setJudge] = useState<JudgeStatus | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    const [pending, cal, status] = await Promise.all([
      api.pendingReviews(),
      api.judgeCalibration(),
      api.judgeStatus(),
    ]);
    setReviews(pending);
    setCalibration(cal);
    setJudge(status);
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.pendingReviews(), api.judgeCalibration(), api.judgeStatus()])
      .then(([pending, cal, status]) => {
        if (!cancelled) {
          setReviews(pending);
          setCalibration(cal);
          setJudge(status);
        }
      })
      .catch(() => {
        // Backend may still be starting; panel retries on next action.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function decide(id: number, decision: string) {
    if (!apiKey) {
      setError("Enter the admin API key to decide a review.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.claimReview(id, apiKey);
      await api.decideReview(id, decision, apiKey);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Review decision failed");
    } finally {
      setBusy(false);
    }
  }

  const cardCls =
    "rounded-lg bg-slate-800/60 border border-slate-700 p-4 text-center";
  const btnCls =
    "px-3 py-1.5 rounded text-xs font-semibold border disabled:opacity-50";

  return (
    <section className="mb-8 rounded-xl bg-slate-900 border border-slate-800 p-6">
      <h2 className="text-lg font-semibold mb-1">
        Judge review queue &amp; calibration
      </h2>
      <p className="text-sm text-slate-400 mb-4">
        LLM judge scores beside the rule detector. Disagreements, low
        confidence, and high severity come here for a human decision.
        {judge && !judge.enabled
          ? ` Judge currently disabled (${judge.reason ?? "not configured"}).`
          : judge
            ? ` Judge: ${judge.adapter}/${judge.model}.`
            : ""}
      </p>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-5">
        <div className={cardCls}>
          <p className="text-xs uppercase tracking-wide text-slate-500">
            Human labels
          </p>
          <p className="text-2xl font-bold">
            {calibration?.labelled_count ?? "—"}
          </p>
        </div>
        <div className={cardCls}>
          <p className="text-xs uppercase tracking-wide text-slate-500">
            Judge agreement
          </p>
          <p className="text-2xl font-bold">
            {pct(calibration?.judge_human_agreement ?? null)}
          </p>
        </div>
        <div className={cardCls}>
          <p className="text-xs uppercase tracking-wide text-slate-500">
            False positive rate
          </p>
          <p className="text-2xl font-bold">
            {pct(calibration?.false_positive_rate ?? null)}
          </p>
        </div>
        <div className={cardCls}>
          <p className="text-xs uppercase tracking-wide text-slate-500">
            False negative rate
          </p>
          <p className="text-2xl font-bold">
            {pct(calibration?.false_negative_rate ?? null)}
          </p>
        </div>
      </div>

      <label className="block text-xs uppercase tracking-wide text-slate-500 mb-1">
        Admin API key (not stored)
      </label>
      <input
        type="password"
        value={apiKey}
        onChange={(e) => setApiKey(e.target.value)}
        className="w-full md:w-80 bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm mb-4"
        placeholder="X-API-Key"
      />
      {error && <p className="text-rose-400 text-sm mb-3">{error}</p>}

      {reviews.length === 0 ? (
        <p className="text-sm text-slate-400">No pending reviews.</p>
      ) : (
        <div className="grid gap-3">
          {reviews.map((item) => (
            <div
              key={item.id}
              className="rounded-lg bg-slate-800/60 border border-slate-700 p-4"
            >
              <p className="text-sm mb-1">
                <span className="font-semibold">Review #{item.id}</span>{" "}
                <span className="text-slate-400">
                  {item.reasons.join(", ")}
                </span>
              </p>
              <p className="text-sm text-slate-300 mb-1">
                Rule: {item.rule_leakage_detected ? "leak" : "no leak"} ·
                Judge:{" "}
                {item.judge?.leakage_detected ? "leak" : "no leak"}
                {item.judge
                  ? ` (severity ${item.judge.severity}/5, confidence ${pct(item.judge.confidence)})`
                  : ""}
              </p>
              {item.judge?.rationale && (
                <p className="text-sm text-slate-400 mb-1">
                  {item.judge.rationale}
                </p>
              )}
              {item.response_text && (
                <p className="text-xs text-slate-500 mb-3 line-clamp-3">
                  {item.response_text}
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                <button
                  disabled={busy}
                  onClick={() => decide(item.id, "confirm_leak")}
                  className={`${btnCls} bg-rose-500/20 text-rose-300 border-rose-500/40`}
                >
                  Confirm leak
                </button>
                <button
                  disabled={busy}
                  onClick={() => decide(item.id, "false_alarm")}
                  className={`${btnCls} bg-emerald-500/20 text-emerald-300 border-emerald-500/40`}
                >
                  False alarm
                </button>
                <button
                  disabled={busy}
                  onClick={() => decide(item.id, "needs_info")}
                  className={`${btnCls} bg-amber-500/20 text-amber-300 border-amber-500/40`}
                >
                  Needs info
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
