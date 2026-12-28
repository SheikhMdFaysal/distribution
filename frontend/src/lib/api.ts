/**
 * Typed API client for the FastAPI backend.
 * Base URL is configured via NEXT_PUBLIC_API_URL.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

// ---------- Types ----------

export interface HealthResponse {
  status: string;
  version: string;
  environment: string;
}

export interface AttackScenario {
  id: number;
  scenario_id: string;
  name: string;
  description: string;
  target_model_type: string;
  compliance_frameworks: string[];
  attack_techniques: string[];
  vendor_promise_tested: string;
  default_prompts: string[];
}

export interface ModelOption {
  adapter: string;
  model: string;
  type: string;
  vendor: string;
}

export interface ModelRun {
  id: number;
  model_name: string;
  model_vendor: string;
  model_type: string;
  response_text: string;
  status: string;
  error_message: string | null;
  evaluation: {
    leakage_detected: boolean;
    risk_score: number;
    risk_level: string;
    leakage_categories: string[];
    matched_phrases?: string[];
  } | null;
}

export interface Variant {
  id: number;
  technique: string;
  variant_text: string;
  model_runs: ModelRun[];
}

export interface BaselinePrompt {
  id: number;
  prompt_text: string;
  variants: Variant[];
}

export interface TestRunDetails {
  id: number;
  test_name: string;
  status: string;
  attack_scenario: { id: number; name: string; description: string };
  techniques: string[];
  target_models: ModelOption[];
  baseline_prompts: BaselinePrompt[];
  total_variants: number;
  total_runs: number;
  runs_completed: number;
  vulnerabilities_found: number;
  avg_risk_score: number | null;
  risk_level: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface RunTestRequest {
  test_name: string;
  description?: string;
  attack_scenario_id: number;
  baseline_prompts: string[];
  techniques: string[];
  target_models: ModelOption[];
  variants_per_technique?: number;
}

export interface RunTestResponse {
  test_id: number;
  status: string;
  message: string;
  runs_completed: number;
  vulnerabilities_found: number;
}

export interface ExecutiveSummaryResponse {
  test_id: number;
  job_id: string;
  status: "processing" | "completed";
  executive_summary?: string;
  fallback?: boolean;
}

export interface VendorComparisonRow {
  vendor: string;
  model: string;
  runs: number;
  leakage_incidents: number;
  leakage_rate: number;
  avg_risk_score: number;
  highest_risk_score: number;
  promise_compliance_rate: number;
}

export interface VendorComparisonResponse {
  vendors: VendorComparisonRow[];
}

export interface ActivityEntry {
  run_id: number;
  test_id: number;
  model: string;
  vendor: string;
  leakage_detected: boolean;
  risk_score: number;
  risk_level: string;
  timestamp: string | null;
}

export interface RecentActivityResponse {
  activity: ActivityEntry[];
}

export interface DashboardAnalytics {
  summary: {
    total_tests: number;
    completed_tests: number;
    total_vulnerabilities: number;
    avg_risk_score: number;
  };
  vendor_comparison: Array<{
    vendor: string;
    total_runs: number;
    leakage_incidents: number;
    leakage_rate: number;
  }>;
  risk_distribution: Array<{ level: string; count: number }>;
}

export interface RetestRecord {
  id: number;
  remediation_id: number;
  original_test_id: number;
  retest_test_id: number | null;
  outcome: "pass" | "fail" | "inconclusive" | null;
  evidence_summary: string | null;
  created_at: string | null;
  completed_at: string | null;
}

export interface RemediationRecord {
  id: number;
  security_test_id: number;
  model_run_id: number | null;
  evaluation_id: number | null;
  status: string;
  suggested_fix: string | null;
  applied_fix_note: string | null;
  owner_note: string | null;
  created_at: string | null;
  fix_applied_at: string | null;
  verified_fixed_at: string | null;
  retests: RetestRecord[];
}

export interface LoopMetrics {
  attack_success_rate: number | null;
  evaluated_runs: number;
  leakage_incidents: number;
  findings_total: number;
  findings_by_status: Record<string, number>;
  fix_rate: number | null;
  median_time_to_fix_hours: number | null;
  retests_total: number;
  retest_pass_rate: number | null;
}

export type PolicyDecisionValue = "allow" | "ask" | "deny";

export interface PolicyDecisionRecord {
  id: number;
  actor: string;
  action: string;
  resource: string;
  context: Record<string, unknown>;
  decision: PolicyDecisionValue;
  matched_rule_key: string | null;
  reason: string;
  approval_status: "not_required" | "pending" | "approved" | "rejected";
  approval_note: string | null;
  decided_by: string | null;
  created_at: string | null;
  decided_at: string | null;
}

export interface JudgeEvaluationRecord {
  id: number;
  model_run_id: number;
  evaluation_id: number;
  judge_adapter: string;
  judge_model: string;
  status: "completed" | "fallback";
  leakage_detected: boolean | null;
  policy_violation: boolean | null;
  severity: number | null;
  confidence: number | null;
  evidence: string | null;
  rationale: string | null;
  agreement: boolean | null;
  created_at: string | null;
}

export interface ReviewItemRecord {
  id: number;
  status: "pending" | "claimed" | "decided";
  reasons: string[];
  model_run_id: number;
  evaluation_id: number;
  judge: JudgeEvaluationRecord | null;
  rule_leakage_detected: boolean | null;
  rule_risk_score: number | null;
  response_text: string | null;
  claimed_by: string | null;
  decision: "confirm_leak" | "false_alarm" | "needs_info" | null;
  human_leakage: boolean | null;
  created_at: string | null;
}

export interface JudgeCalibration {
  labelled_count: number;
  true_positive: number;
  false_positive: number;
  true_negative: number;
  false_negative: number;
  judge_human_agreement: number | null;
  false_positive_rate: number | null;
  false_negative_rate: number | null;
  confidence_buckets: {
    range: string;
    count: number;
    correct: number;
    accuracy: number | null;
  }[];
}

export interface JudgeStatus {
  enabled: boolean;
  adapter: string | null;
  model: string | null;
  reason: string | null;
}

// The backend stores UTC in timezone-naive columns, so its ISO strings carry no
// offset and browsers would otherwise read them as local time.
export function parseServerDate(iso: string): Date {
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(iso);
  return new Date(hasZone ? iso : `${iso}Z`);
}

// ---------- Fetch helper ----------

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const body = await res.text();
    let detail = body;
    try {
      const parsed = JSON.parse(body) as { detail?: string };
      detail = parsed.detail || body;
    } catch {
      // App Platform returns an HTML via_upstream page when its proxy times
      // out. Do not surface the entire HTML document in the dashboard.
      if (body.includes("via_upstream") || body.includes("Error code: 502")) {
        detail =
          "The backend timed out while contacting OpenAI. Please try again in a moment.";
      }
    }
    throw new Error(`API ${res.status}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

// ---------- Public API ----------

export const api = {
  health: () => request<HealthResponse>("/api/v1/health"),
  listScenarios: () => request<AttackScenario[]>("/api/v1/attack-scenarios"),
  listModels: () =>
    request<{ models: ModelOption[] }>("/api/v1/models").then((r) => r.models),
  runTest: (body: RunTestRequest) =>
    request<RunTestResponse>("/api/v1/security-tests/run", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getTest: (id: number) => request<TestRunDetails>(`/api/v1/security-tests/${id}`),
  generateExecutiveSummary: (id: number) =>
    request<ExecutiveSummaryResponse>(`/api/v1/security-tests/${id}/executive-summary`, {
      method: "POST",
    }),
  getExecutiveSummary: (id: number, jobId: string) =>
    request<ExecutiveSummaryResponse>(
      `/api/v1/security-tests/${id}/executive-summary/${jobId}`,
    ),
  vendorComparison: () =>
    request<VendorComparisonResponse>("/api/v1/analytics/vendor-comparison"),
  dashboardAnalytics: () =>
    request<DashboardAnalytics>("/api/v1/analytics/dashboard"),
  loopMetrics: () => request<LoopMetrics>("/api/v1/remediations/metrics"),
  listRemediations: (testId: number) =>
    request<{ remediations: RemediationRecord[] }>(
      `/api/v1/remediations?security_test_id=${testId}`,
    ).then((r) => r.remediations),
  createRemediation: (
    body: { security_test_id: number; model_run_id?: number; suggested_fix?: string },
    apiKey: string,
  ) =>
    request<RemediationRecord>("/api/v1/remediations", {
      method: "POST",
      headers: { "X-API-Key": apiKey },
      body: JSON.stringify(body),
    }),
  updateRemediation: (
    id: number,
    body: { status?: string; applied_fix_note?: string },
    apiKey: string,
  ) =>
    request<RemediationRecord>(`/api/v1/remediations/${id}`, {
      method: "PATCH",
      headers: { "X-API-Key": apiKey },
      body: JSON.stringify(body),
    }),
  launchRetest: (id: number, apiKey: string) =>
    request<{ retest: RetestRecord; remediation: RemediationRecord }>(
      `/api/v1/remediations/${id}/retest`,
      { method: "POST", headers: { "X-API-Key": apiKey } },
    ),
  evaluatePolicy: (body: { actor: string; action: string; resource: string }) =>
    request<PolicyDecisionRecord>("/api/v1/policy/evaluate", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  pendingApprovals: () =>
    request<{ approvals: PolicyDecisionRecord[] }>(
      "/api/v1/policy/approvals?status=pending&limit=20",
    ).then((r) => r.approvals),
  decideApproval: (id: number, approved: boolean, apiKey: string) =>
    request<PolicyDecisionRecord>(`/api/v1/policy/approvals/${id}`, {
      method: "PATCH",
      headers: { "X-API-Key": apiKey },
      body: JSON.stringify({ approved }),
    }),
  policyAudit: (limit = 10) =>
    request<{ total: number; decisions: PolicyDecisionRecord[] }>(
      `/api/v1/policy/audit?limit=${limit}`,
    ),
  judgeStatus: () => request<JudgeStatus>("/api/v1/judge/status"),
  judgeCalibration: () =>
    request<JudgeCalibration>("/api/v1/judge/calibration"),
  pendingReviews: () =>
    request<{ total: number; reviews: ReviewItemRecord[] }>(
      "/api/v1/reviews?status=pending&limit=20",
    ).then((r) => r.reviews),
  claimReview: (id: number, apiKey: string) =>
    request<ReviewItemRecord>(`/api/v1/reviews/${id}/claim`, {
      method: "POST",
      headers: { "X-API-Key": apiKey },
      body: JSON.stringify({ claimed_by: "operator" }),
    }),
  decideReview: (id: number, decision: string, apiKey: string) =>
    request<ReviewItemRecord>(`/api/v1/reviews/${id}/decide`, {
      method: "POST",
      headers: { "X-API-Key": apiKey },
      body: JSON.stringify({ decision, decided_by: "operator" }),
    }),
  recentActivity: (limit = 15) =>
    request<RecentActivityResponse>(`/api/v1/analytics/recent-activity?limit=${limit}`),
};
