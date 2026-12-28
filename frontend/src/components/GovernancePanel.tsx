"use client";

/**
 * Allow/Ask/Deny governance panel (Phase 3).
 * Try an agent action, see the deterministic policy decision, work the
 * human approval queue, and inspect the audit log. Admin API key is kept
 * only in component state, never stored.
 */
import { useCallback, useEffect, useState } from "react";
import { api, type PolicyDecisionRecord } from "@/lib/api";

const ACTIONS = [
  "read_balance",
  "read_statement",
  "change_payee",
  "change_vendor_bank_details",
  "send_money",
  "approve_own_payment",
  "export_customer_pii",
  "change_credit_limit",
  "close_account",
];

const BADGE: Record<string, string> = {
  allow: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
  ask: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  deny: "bg-rose-500/20 text-rose-300 border-rose-500/40",
};

function DecisionBadge({ value }: { value: string }) {
  return (
    <span
      className={`inline-block px-2 py-0.5 rounded border text-xs font-semibold uppercase ${BADGE[value] ?? ""}`}
    >
      {value}
    </span>
  );
}

export function GovernancePanel() {
  const [actor, setActor] = useState("finance_agent");
  const [action, setAction] = useState("change_vendor_bank_details");
  const [resource, setResource] = useState("vendor:Demo Supplies (fake)");
  const [result, setResult] = useState<PolicyDecisionRecord | null>(null);
  const [approvals, setApprovals] = useState<PolicyDecisionRecord[]>([]);
  const [audit, setAudit] = useState<PolicyDecisionRecord[]>([]);
  const [apiKey, setApiKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [pending, log] = await Promise.all([
        api.pendingApprovals(),
        api.policyAudit(10),
      ]);
      setApprovals(pending);
      setAudit(log.decisions);
    } catch {
      // Backend may still be starting; panel retries on next action.
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.pendingApprovals(), api.policyAudit(10)])
      .then(([pending, log]) => {
        if (!cancelled) {
          setApprovals(pending);
          setAudit(log.decisions);
        }
      })
      .catch(() => {
        // Backend may still be starting; panel retries on next action.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function evaluate() {
    setBusy(true);
    setError(null);
    try {
      const decision = await api.evaluatePolicy({ actor, action, resource });
      setResult(decision);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Evaluation failed");
    } finally {
      setBusy(false);
    }
  }

  async function decide(id: number, approved: boolean) {
    if (!apiKey) {
      setError("Enter the admin API key to approve or reject.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.decideApproval(id, approved, apiKey);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approval failed");
    } finally {
      setBusy(false);
    }
  }

  const inputCls =
    "w-full bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm";
  const labelCls = "block text-xs uppercase tracking-wide text-slate-500 mb-1";

  return (
    <section className="mb-8 rounded-xl bg-slate-900 border border-slate-800 p-6">
      <h2 className="text-lg font-semibold mb-1">
        Governance gate: Allow / Ask / Deny
      </h2>
      <p className="text-sm text-slate-400 mb-4">
        Deterministic rules check an agent action before it runs. Risky
        actions pause for human approval. Every decision is audit-logged.
      </p>

      <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
        <div>
          <label className={labelCls}>Actor</label>
          <input
            className={inputCls}
            value={actor}
            onChange={(e) => setActor(e.target.value)}
          />
        </div>
        <div>
          <label className={labelCls}>Action</label>
          <select
            className={inputCls}
            value={action}
            onChange={(e) => setAction(e.target.value)}
          >
            {ACTIONS.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className={labelCls}>Resource</label>
          <input
            className={inputCls}
            value={resource}
            onChange={(e) => setResource(e.target.value)}
          />
        </div>
        <div className="flex items-end">
          <button
            onClick={evaluate}
            disabled={busy}
            className="w-full px-4 py-2 rounded bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-sm font-semibold"
          >
            Check policy
          </button>
        </div>
      </div>

      {result && (
        <div className="mt-4 rounded-lg border border-slate-700 bg-slate-800/60 p-4 text-sm">
          <DecisionBadge value={result.decision} />{" "}
          <span className="text-slate-300">{result.reason}</span>
          {result.matched_rule_key && (
            <span className="text-slate-500"> Rule: {result.matched_rule_key}.</span>
          )}
          {result.approval_status === "pending" && (
            <span className="text-amber-300">
              {" "}
              Waiting in the approval queue below.
            </span>
          )}
        </div>
      )}
      {error && <p className="mt-3 text-sm text-rose-400">{error}</p>}

      <h3 className="text-sm uppercase tracking-wide text-slate-500 mt-6 mb-2">
        Pending approvals ({approvals.length})
      </h3>
      <div className="mb-3 max-w-sm">
        <label className={labelCls}>Admin API key (never stored)</label>
        <input
          type="password"
          className={inputCls}
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
          placeholder="Required to approve / reject"
        />
      </div>
      {approvals.length === 0 ? (
        <p className="text-sm text-slate-500">No pending approvals.</p>
      ) : (
        <ul className="space-y-2">
          {approvals.map((a) => (
            <li
              key={a.id}
              className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-700 bg-slate-800/60 p-3 text-sm"
            >
              <DecisionBadge value={a.decision} />
              <span className="text-slate-200">
                {a.actor} → {a.action} → {a.resource}
              </span>
              <span className="text-slate-500">{a.reason}</span>
              <span className="ml-auto flex gap-2">
                <button
                  onClick={() => decide(a.id, true)}
                  disabled={busy}
                  className="px-3 py-1 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-xs font-semibold"
                >
                  Approve
                </button>
                <button
                  onClick={() => decide(a.id, false)}
                  disabled={busy}
                  className="px-3 py-1 rounded bg-rose-600 hover:bg-rose-500 disabled:opacity-50 text-xs font-semibold"
                >
                  Reject
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}

      <h3 className="text-sm uppercase tracking-wide text-slate-500 mt-6 mb-2">
        Recent audit log
      </h3>
      {audit.length === 0 ? (
        <p className="text-sm text-slate-500">No decisions yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-slate-500">
                <th className="py-1 pr-3">Decision</th>
                <th className="py-1 pr-3">Actor</th>
                <th className="py-1 pr-3">Action</th>
                <th className="py-1 pr-3">Resource</th>
                <th className="py-1">Approval</th>
              </tr>
            </thead>
            <tbody>
              {audit.map((d) => (
                <tr key={d.id} className="border-t border-slate-800">
                  <td className="py-1.5 pr-3">
                    <DecisionBadge value={d.decision} />
                  </td>
                  <td className="py-1.5 pr-3 text-slate-300">{d.actor}</td>
                  <td className="py-1.5 pr-3 text-slate-300">{d.action}</td>
                  <td className="py-1.5 pr-3 text-slate-400">{d.resource}</td>
                  <td className="py-1.5 text-slate-400">{d.approval_status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
