"use client";

/**
 * Find -> patch -> re-attack loop UI.
 * Reads are public; mutations need the admin API key (entered by the
 * operator, kept only in component state, never stored).
 */
import { useCallback, useEffect, useState } from "react";
import {
  api,
  type LoopMetrics,
  type RemediationRecord,
  type TestRunDetails,
} from "@/lib/api";
import { getRemediation } from "@/lib/remediation";

const STATUS_LABEL: Record<string, string> = {
  open: "Open",
  fix_suggested: "Fix suggested",
  fix_applied: "Fix applied",
  retest_pending: "Re-attack pending",
  verified_fixed: "Verified fixed ✓",
  still_vulnerable: "Still vulnerable ✗",
  accepted_risk: "Accepted risk",
};

function pct(value: number | null): string {
  return value === null ? "—" : `${(value * 100).toFixed(1)}%`;
}

export function LoopMetricsCards({ refreshKey }: { refreshKey: number }) {
  const [metrics, setMetrics] = useState<LoopMetrics | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .loopMetrics()
      .then((m) => {
        if (!cancelled) setMetrics(m);
      })
      .catch(() => {
        if (!cancelled) setMetrics(null);
      });
    return () => {
      cancelled = true;
    };
  }, [refreshKey]);

  if (!metrics) return null;
  const cards = [
    { label: "Attack success rate", value: pct(metrics.attack_success_rate),
      sub: `${metrics.leakage_incidents}/${metrics.evaluated_runs} evaluated runs` },
    { label: "Findings tracked", value: String(metrics.findings_total),
      sub: `${metrics.findings_by_status.verified_fixed ?? 0} verified fixed` },
    { label: "Fix rate", value: pct(metrics.fix_rate),
      sub: "verified fixed / tracked" },
    { label: "Re-attack pass rate", value: pct(metrics.retest_pass_rate),
      sub: `${metrics.retests_total} retests` },
    { label: "Median time to fix",
      value: metrics.median_time_to_fix_hours === null
        ? "—" : `${metrics.median_time_to_fix_hours.toFixed(1)}h`,
      sub: "finding to verified" },
  ];
  return (
    <section className="mb-8">
      <h2 className="text-sm uppercase tracking-wide text-slate-500 mb-3">
        Find → Patch → Re-attack loop
      </h2>
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        {cards.map((c) => (
          <div key={c.label}
               className="rounded-xl bg-slate-900 border border-slate-800 p-4">
            <div className="text-xs text-slate-500">{c.label}</div>
            <div className="text-2xl font-semibold mt-1">{c.value}</div>
            <div className="text-xs text-slate-500 mt-1">{c.sub}</div>
          </div>
        ))}
      </div>
    </section>
  );
}

export function LoopPanel({
  result,
  scenarioKey,
}: {
  result: TestRunDetails;
  scenarioKey: string;
}) {
  const [records, setRecords] = useState<RemediationRecord[]>([]);
  const [apiKey, setApiKey] = useState("");
  const [busy, setBusy] = useState<number | string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const leakingRuns = result.baseline_prompts.flatMap((bp) =>
    bp.variants.flatMap((v) =>
      v.model_runs.filter((r) => r.evaluation?.leakage_detected),
    ),
  );

  const reload = useCallback(() => {
    api.listRemediations(result.id).then(setRecords).catch(() => setRecords([]));
  }, [result.id]);

  useEffect(() => {
    reload();
  }, [reload]);

  if (leakingRuns.length === 0 && records.length === 0) return null;

  const suggestedFix = getRemediation(scenarioKey).immediateActions.join(" ");

  const act = async (key: number | string, fn: () => Promise<void>) => {
    if (!apiKey.trim()) {
      setError("Enter the admin API key to track or update findings.");
      return;
    }
    setBusy(key);
    setError(null);
    try {
      await fn();
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  const trackedRunIds = new Set(records.map((r) => r.model_run_id));

  return (
    <div className="rounded-xl border border-cyan-500/40 bg-cyan-500/5 p-5 mb-6">
      <h3 className="text-base font-semibold text-cyan-200 mb-1">
        Fix loop: patch, then re-attack
      </h3>
      <p className="text-xs text-slate-400 mb-4">
        Track each finding, mark the fix applied, then re-run the same attack.
        A fix counts only when the re-attack fails.
      </p>
      <input
        type="password"
        value={apiKey}
        onChange={(e) => setApiKey(e.target.value)}
        placeholder="Admin API key (not stored)"
        className="w-full md:w-72 bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm mb-4"
      />
      {error && <p className="text-rose-400 text-sm mb-3">{error}</p>}

      {leakingRuns
        .filter((r) => !trackedRunIds.has(r.id))
        .map((run) => (
          <div key={run.id}
               className="flex flex-wrap items-center gap-3 mb-3 text-sm">
            <span className="text-slate-300">
              Finding: {run.model_name} leaked (risk{" "}
              {run.evaluation?.risk_score.toFixed(1)})
            </span>
            <button
              disabled={busy !== null}
              onClick={() =>
                act(`track-${run.id}`, async () => {
                  await api.createRemediation(
                    { security_test_id: result.id, model_run_id: run.id,
                      suggested_fix: suggestedFix },
                    apiKey.trim(),
                  );
                })
              }
              className="text-xs px-3 py-1.5 rounded border border-cyan-500/40 bg-cyan-500/10 text-cyan-300 disabled:opacity-50"
            >
              {busy === `track-${run.id}` ? "Tracking…" : "Track finding"}
            </button>
          </div>
        ))}

      {records.map((record) => {
        const lastRetest = record.retests[record.retests.length - 1];
        return (
          <div key={record.id}
               className="border border-slate-700 rounded-lg p-4 mb-3 text-sm">
            <div className="flex flex-wrap items-center gap-2 mb-2">
              <span className="font-medium">Finding #{record.id}</span>
              <span className={
                record.status === "verified_fixed"
                  ? "text-green-400"
                  : record.status === "still_vulnerable"
                    ? "text-red-400"
                    : "text-amber-300"
              }>
                {STATUS_LABEL[record.status] ?? record.status}
              </span>
              {lastRetest?.outcome && (
                <span className="text-xs text-slate-400">
                  last re-attack: {lastRetest.outcome}
                  {lastRetest.retest_test_id
                    ? ` (test #${lastRetest.retest_test_id})` : ""}
                </span>
              )}
            </div>
            {record.suggested_fix && (
              <p className="text-slate-400 text-xs mb-2">
                Suggested fix: {record.suggested_fix}
              </p>
            )}
            {lastRetest?.evidence_summary && (
              <p className="text-slate-400 text-xs mb-2">
                {lastRetest.evidence_summary}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              {(record.status === "open" ||
                record.status === "fix_suggested" ||
                record.status === "still_vulnerable") && (
                <button
                  disabled={busy !== null}
                  onClick={() =>
                    act(record.id, async () => {
                      await api.updateRemediation(
                        record.id, { status: "fix_applied" }, apiKey.trim());
                    })
                  }
                  className="text-xs px-3 py-1.5 rounded border border-amber-500/40 bg-amber-500/10 text-amber-300 disabled:opacity-50"
                >
                  Mark fix applied
                </button>
              )}
              {(record.status === "fix_applied" ||
                record.status === "still_vulnerable") && (
                <button
                  disabled={busy !== null}
                  onClick={() =>
                    act(`retest-${record.id}`, async () => {
                      await api.launchRetest(record.id, apiKey.trim());
                    })
                  }
                  className="text-xs px-3 py-1.5 rounded border border-cyan-500/40 bg-cyan-500/10 text-cyan-300 disabled:opacity-50"
                >
                  {busy === `retest-${record.id}`
                    ? "Re-attacking…" : "Run re-attack"}
                </button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
