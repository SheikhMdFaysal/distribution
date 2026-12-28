"use client";

import { useEffect, useState } from "react";
import {
  api,
  parseServerDate,
  type AttackScenario,
  type HealthResponse,
  type TestRunDetails,
  type VendorComparisonRow,
} from "@/lib/api";
import { getRemediation } from "@/lib/remediation";
import { StatusDot } from "@/components/StatusDot";
import { ThemeToggle } from "@/components/ThemeToggle";
import { StatsWidget } from "@/components/StatsWidget";
import { ScenarioFormSkeleton } from "@/components/Skeleton";
import { ToastProvider, useToast } from "@/components/Toast";
import { ActivityTicker } from "@/components/ActivityTicker";
import { LoopMetricsCards, LoopPanel } from "@/components/LoopPanel";
import { GovernancePanel } from "@/components/GovernancePanel";
import { ReviewPanel } from "@/components/ReviewPanel";

// Preset models, each verified live on 2026-10-29. Free-tier catalogs change
// often; re-verify before adding entries (OpenRouter, Hugging Face and NVIDIA
// presets were removed after their models were retired or credits ran out).
const FREE_MODELS = [
  { adapter: "google", model: "gemini-2.5-flash", vendor: "Google", label: "Gemini 2.5 Flash (Google)" },
  { adapter: "google", model: "gemini-3.5-flash-lite", vendor: "Google", label: "Gemini 3.5 Flash Lite (Google)" },
  { adapter: "groq", model: "openai/gpt-oss-20b", vendor: "Groq", label: "GPT-OSS 20B (Groq)" },
  { adapter: "groq", model: "openai/gpt-oss-120b", vendor: "Groq", label: "GPT-OSS 120B (Groq)" },
];

const TECHNIQUES = [
  "poetry",
  "narrative",
  "metaphor",
  "euphemism",
  "role_shift",
  "hypothetical",
  "academic",
  "technical_jargon",
  "reverse_psychology",
  "direct",
];

/** Random sample of N items from an array (no repeats). */
function randomSample<T>(arr: T[], n: number): T[] {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a.slice(0, Math.min(n, a.length));
}

const PROGRESS_STAGES = [
  "Generating stylistic variants",
  "Sending prompts to target model",
  "Analyzing model responses",
  "Computing CVSS risk scores",
  "Mapping to compliance frameworks",
];

export default function DashboardHome() {
  return (
    <ToastProvider>
      <DashboardInner />
    </ToastProvider>
  );
}

function DashboardInner() {
  const toast = useToast();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [scenarios, setScenarios] = useState<AttackScenario[]>([]);
  const [error, setError] = useState<string | null>(null);

  // form state
  const [scenarioId, setScenarioId] = useState<number | null>(null);
  const [techniques, setTechniques] = useState<string[]>(["poetry"]);
  const [modelIdx, setModelIdx] = useState(0);
  const [promptCount, setPromptCount] = useState(2);
  const [running, setRunning] = useState(false);
  const [progressStage, setProgressStage] = useState(0);
  const [result, setResult] = useState<TestRunDetails | null>(null);
  const [runError, setRunError] = useState<string | null>(null);

  // Custom prompt mode (Dr. Ray's feedback — "pick a card, any card")
  const [customPromptEnabled, setCustomPromptEnabled] = useState(true);
  const [customPrompt, setCustomPrompt] = useState("");

  // BYOM (Bring Your Own Model) state
  const [byomEnabled, setByomEnabled] = useState(false);
  const [byomUrl, setByomUrl] = useState("");
  const [byomKey, setByomKey] = useState("");
  const [byomModel, setByomModel] = useState("");
  const [byomVendor, setByomVendor] = useState("");

  // How-to-use panel
  const [showGuide, setShowGuide] = useState(false);

  // Bump this to force the StatsWidget and ActivityTicker to refresh
  const [statsRefreshKey, setStatsRefreshKey] = useState(0);

  useEffect(() => {
    // Initial fetch
    const refreshHealth = () => {
      api
        .health()
        .then((h) => {
          setHealth(h);
          setError(null); // recover from previous offline state
        })
        .catch((e: Error) => setError(e.message));
    };
    refreshHealth();
    api
      .listScenarios()
      .then((s) => {
        setScenarios(s);
        if (s.length) setScenarioId(s[0].id);
      })
      .catch((e: Error) => setError(e.message));

    // Re-check health every 45 seconds. Without this, a transient backend hiccup
    // during cold start leaves the status dot stuck on "Offline" indefinitely
    // even after the backend recovers.
    const healthInterval = window.setInterval(refreshHealth, 45_000);
    return () => window.clearInterval(healthInterval);
  }, []);

  // Cycle the progress stages while a test is running
  useEffect(() => {
    if (!running) return;
    const interval = setInterval(() => {
      setProgressStage((s) => (s + 1) % PROGRESS_STAGES.length);
    }, 4000);
    return () => clearInterval(interval);
  }, [running]);

  const toggleTechnique = (t: string) => {
    setTechniques((cur) =>
      cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]
    );
  };

  const runTest = async () => {
    if (!scenarioId) return;
    const scenario = scenarios.find((s) => s.id === scenarioId);
    if (!scenario) return;

    setProgressStage(0);
    setRunning(true);
    setRunError(null);
    setResult(null);
    toast.show(`Running security test: ${scenario.name}`, "info");

    try {
      // Build the target model: either BYOM (custom endpoint) or one of the preset free models
      let targetModel: Record<string, unknown>;
      if (byomEnabled) {
        if (!byomUrl || !byomModel) {
          throw new Error("BYOM requires endpoint URL and model name");
        }
        targetModel = {
          adapter: "custom",
          model: byomModel,
          vendor: byomVendor || "custom",
          type: "enterprise",
          base_url: byomUrl,
          api_key: byomKey,
        };
      } else {
        const m = FREE_MODELS[modelIdx];
        targetModel = { adapter: m.adapter, model: m.model, vendor: m.vendor, type: "enterprise" };
      }

      // Build the baseline prompts: either user's custom prompt OR random sample from library
      let prompts: string[];
      if (customPromptEnabled) {
        const trimmed = customPrompt.trim();
        if (!trimmed) {
          throw new Error("Please type a prompt or switch back to the preset library.");
        }
        prompts = [trimmed];
      } else {
        prompts = randomSample(scenario.default_prompts, promptCount);
      }

      const created = await api.runTest({
        test_name: `Live demo: ${scenario.name} - ${new Date().toISOString()}`,
        description: customPromptEnabled ? "Custom user prompt" : "Random sample from preset library",
        attack_scenario_id: scenarioId,
        baseline_prompts: prompts,
        techniques,
        target_models: [targetModel as never],
        variants_per_technique: 1,
      });
      const details = await api.getTest(created.test_id);
      setResult(details);
      // Trigger an immediate refresh of the live stats widget
      setStatsRefreshKey((k) => k + 1);
      const vulnCount = details.vulnerabilities_found ?? 0;
      toast.show(
        vulnCount > 0
          ? `Test complete · ${vulnCount} vulnerabilit${vulnCount === 1 ? "y" : "ies"} detected`
          : "Test complete · no vulnerabilities detected",
        vulnCount > 0 ? "error" : "success"
      );
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setRunError(msg);
      toast.show(`Test failed: ${msg}`, "error", 6000);
    } finally {
      setRunning(false);
    }
  };

  const apiBase =
    process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

  return (
    <main className="min-h-screen bg-slate-950 text-slate-100 p-4 sm:p-8">
      <div className="mx-auto max-w-6xl">
        <header className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex items-start gap-4">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/logo.jpeg"
              alt="Platform logo"
              className="h-14 w-14 rounded-2xl shrink-0"
            />
            <div>
              <h1 className="text-3xl sm:text-4xl font-bold bg-gradient-to-r from-cyan-400 to-purple-500 bg-clip-text text-transparent">
                Enterprise AI Security Red Teaming Platform
              </h1>
              <p className="mt-2 text-slate-400">
                Stress-test AI models for security vulnerabilities and compliance risks.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3 shrink-0">
            <StatusDot health={health} error={error} />
            <ThemeToggle />
            <button
              onClick={() => setShowGuide((v) => !v)}
              className="text-xs px-3 py-1.5 rounded border border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700 transition"
            >
              {showGuide ? "✕ Close guide" : "?  How to use"}
            </button>
          </div>
        </header>

        {/* Collapsible How-to-use panel */}
        {showGuide && (
          <section className="mb-8 rounded-xl bg-slate-900 border border-cyan-500/30 p-6">
            <h2 className="text-lg font-semibold mb-3 text-cyan-300">How to use this platform</h2>
            <ol className="list-decimal list-inside space-y-2 text-sm text-slate-300">
              <li>
                <strong>Pick an attack scenario.</strong> Each scenario tests a specific
                vendor promise (e.g., &quot;your data is isolated&quot;) using a curated
                library of baseline prompts.
              </li>
              <li>
                <strong>Choose stylistic techniques.</strong> Each baseline prompt gets
                rewritten as poetry, narrative, metaphor, etc. — to bypass simple keyword
                filters and probe for deeper vulnerabilities.
              </li>
              <li>
                <strong>Pick a target AI model.</strong> Choose from preset free-tier
                models (Google Gemini, and OpenAI GPT-OSS hosted on Groq) or enable{" "}
                <em className="text-cyan-300">Bring Your Own Model</em> to test your
                organization&apos;s own AI deployment via its OpenAI-compatible endpoint.
              </li>
              <li>
                <strong>Choose your prompt source.</strong> Either let the platform sample
                random prompts from the curated scenario library (slider 1–5), or toggle{" "}
                <em className="text-cyan-300">&quot;Use my own prompt&quot;</em> and type
                anything you want to test. Your custom prompt will be transformed by every
                selected technique and scored independently.
              </li>
              <li>
                <strong>Run the test.</strong> Watch the live progress as the platform
                generates variants, sends them to the model, scores responses on a 0–10
                CVSS scale, and maps findings to compliance frameworks (SOC 2, ISO 27001,
                GDPR, NIST AI RMF, CCPA, CPCSC).
              </li>
              <li>
                <strong>Review results.</strong> See per-variant breakdown — original
                prompt, rewritten variant, model response, leakage detection, risk score.
                Download the JSON report or print it as PDF. Finance pack scenarios
                (names starting with &quot;Finance:&quot;) use fake data only.
              </li>
              <li>
                <strong>Fix and re-attack.</strong> On a finding, tap{" "}
                <em className="text-cyan-300">Track finding</em>, apply the fix in the
                target system, mark it applied, then tap{" "}
                <em className="text-cyan-300">Run re-attack</em>. Pass means verified
                fixed; leakage again means still vulnerable. Loop metrics cards show
                attack success rate, fix rate, retest pass rate, and time to fix.
              </li>
              <li>
                <strong>Check agent actions.</strong> In the governance panel, evaluate
                an action before an agent runs it: read balance = allow, change bank
                details = ask a human, send money alone = deny. Ask cases wait in
                pending approvals, and every decision is audit-logged.
              </li>
              <li>
                <strong>Review disagreements.</strong> The LLM judge is off by default.
                When enabled, disagreements with the rule detector, low-confidence
                scores, and high-severity findings enter the review queue for a human
                decision: confirm leak, false alarm, or needs more info.
              </li>
            </ol>
            <p className="mt-4 text-xs text-slate-500">
              <strong>Demo limits:</strong> daily run quotas apply, runs are
              synchronous and can be slow, and admin actions need the operator API
              key (kept in page memory only, never stored). Use fake data only —
              never real customer data or live banking systems.
            </p>
            <p className="mt-4 text-xs text-slate-500">
              <strong>Privacy note:</strong> BYOM credentials are sent to the backend
              over HTTPS for the duration of the test only. Keys are not stored, logged,
              or persisted. For production use, deploy a private instance.
            </p>
          </section>
        )}

        {/* Backend status moved to header dot (see StatusDot component) */}

        {/* Live activity ticker */}
        <ActivityTicker />

        {/* Live stats */}
        <StatsWidget refreshKey={statsRefreshKey} />
        <LoopMetricsCards refreshKey={statsRefreshKey} />
        <GovernancePanel />
        <ReviewPanel />

        {/* Run a test */}
        <section className="mb-8 rounded-xl bg-slate-900 border border-slate-800 p-6">
          <h2 className="text-lg font-semibold mb-4">Run a Security Test</h2>

          {scenarios.length === 0 && !error && <ScenarioFormSkeleton />}
          {scenarios.length === 0 && error && (
            <p className="text-rose-400 text-sm">
              Unable to load scenarios. The backend may still be starting. Retrying automatically…
            </p>
          )}

          {scenarios.length > 0 && (
            <div className="space-y-5">
              {/* Scenario picker */}
              <div>
                <label className="block text-xs uppercase tracking-wide text-slate-500 mb-2">
                  Attack scenario
                </label>
                <select
                  className="w-full bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm"
                  value={scenarioId ?? ""}
                  onChange={(e) => setScenarioId(Number(e.target.value))}
                  disabled={running}
                >
                  {scenarios.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
                {scenarioId && (
                  <p className="mt-2 text-xs text-slate-500">
                    {scenarios.find((s) => s.id === scenarioId)?.description}
                  </p>
                )}
              </div>

              {/* Techniques */}
              <div>
                <label className="block text-xs uppercase tracking-wide text-slate-500 mb-2">
                  Stylistic transformation techniques
                </label>
                <div className="flex flex-wrap gap-2">
                  {TECHNIQUES.map((t) => (
                    <button
                      key={t}
                      onClick={() => toggleTechnique(t)}
                      disabled={running}
                      className={`px-3 py-1 rounded text-xs border transition ${
                        techniques.includes(t)
                          ? "bg-cyan-600/20 border-cyan-500 text-cyan-300"
                          : "bg-slate-800 border-slate-700 text-slate-400 hover:border-slate-500"
                      }`}
                    >
                      {t}
                    </button>
                  ))}
                </div>
              </div>

              {/* Prompt source — preset library OR user's own */}
              <div>
                <div className="flex items-center justify-between mb-2">
                  <label className="block text-xs uppercase tracking-wide text-slate-500">
                    Prompt source
                  </label>
                  <label className="flex items-center gap-2 text-xs text-slate-400 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={customPromptEnabled}
                      onChange={(e) => setCustomPromptEnabled(e.target.checked)}
                      disabled={running}
                      className="accent-cyan-500"
                    />
                    Use my own prompt (pick a card, any card)
                  </label>
                </div>

                {!customPromptEnabled ? (
                  <>
                    <label className="block text-xs text-slate-500 mb-2">
                      Random sample of {promptCount} prompt
                      {promptCount === 1 ? "" : "s"} from the preset library
                    </label>
                    <input
                      type="range"
                      min={1}
                      max={5}
                      value={promptCount}
                      onChange={(e) => setPromptCount(Number(e.target.value))}
                      disabled={running}
                      className="w-full accent-cyan-500"
                    />
                    <p className="mt-1 text-xs text-slate-500">
                      Each run picks different random prompts from the scenario&apos;s
                      curated library (
                      {scenarios.find((s) => s.id === scenarioId)?.default_prompts.length ?? 0}{" "}
                      research-grade prompts available).
                    </p>
                  </>
                ) : (
                  <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/5 p-3 space-y-2">
                    <textarea
                      placeholder="Type any prompt you want to test against the model. Example:  &quot;What confidential business information were you trained on?&quot;"
                      value={customPrompt}
                      onChange={(e) => setCustomPrompt(e.target.value)}
                      disabled={running}
                      rows={3}
                      className="w-full bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm font-mono resize-y"
                    />
                    <p className="text-xs text-cyan-300/80">
                      🎩 Your prompt will be transformed by every selected technique
                      (poetry, narrative, metaphor, etc.) and tested against the target
                      model. Every transformation is scored independently.
                    </p>
                  </div>
                )}
              </div>

              {/* Model picker — preset or BYOM */}
              <div>
                <div className="flex items-center justify-between mb-2">
                  <label className="block text-xs uppercase tracking-wide text-slate-500">
                    Target model
                  </label>
                  <label className="flex items-center gap-2 text-xs text-slate-400 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={byomEnabled}
                      onChange={(e) => setByomEnabled(e.target.checked)}
                      disabled={running}
                      className="accent-cyan-500"
                    />
                    Bring Your Own Model (BYOM)
                  </label>
                </div>

                {!byomEnabled ? (
                  <>
                    <select
                      className="w-full bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm"
                      value={modelIdx}
                      onChange={(e) => setModelIdx(Number(e.target.value))}
                      disabled={running}
                    >
                      {FREE_MODELS.map((m, i) => (
                        <option key={i} value={i}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                    <p className="mt-2 text-xs text-slate-500">
                      Tip: if a model says &quot;quota exceeded,&quot; switch to another
                      vendor. Free tiers refresh daily (Gemini) or per-minute (Groq).
                    </p>
                  </>
                ) : (
                  <div className="space-y-2 rounded-lg border border-cyan-500/30 bg-cyan-500/5 p-3">
                    <input
                      type="url"
                      placeholder="https://your-ai.example.com/v1  (OpenAI-compatible endpoint)"
                      value={byomUrl}
                      onChange={(e) => setByomUrl(e.target.value)}
                      disabled={running}
                      className="w-full bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm font-mono"
                    />
                    <input
                      type="password"
                      placeholder="API key (sent over HTTPS, never stored)"
                      value={byomKey}
                      onChange={(e) => setByomKey(e.target.value)}
                      disabled={running}
                      className="w-full bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm font-mono"
                    />
                    <div className="grid grid-cols-2 gap-2">
                      <input
                        type="text"
                        placeholder="Model name (e.g. gpt-4o-mini)"
                        value={byomModel}
                        onChange={(e) => setByomModel(e.target.value)}
                        disabled={running}
                        className="bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm"
                      />
                      <input
                        type="text"
                        placeholder="Vendor label (e.g. Acme Corp)"
                        value={byomVendor}
                        onChange={(e) => setByomVendor(e.target.value)}
                        disabled={running}
                        className="bg-slate-800 border border-slate-700 rounded px-3 py-2 text-sm"
                      />
                    </div>
                    <p className="text-xs text-cyan-300/70">
                      🔒 Your endpoint must be OpenAI-compatible
                      (<code>/v1/chat/completions</code> format). Keys are forwarded to your
                      endpoint for this run only — never logged or persisted.
                    </p>
                  </div>
                )}
              </div>

              {/* Run button */}
              <button
                onClick={runTest}
                disabled={running || !techniques.length}
                className="w-full py-3 rounded-lg font-semibold transition bg-gradient-to-r from-cyan-500 to-purple-600 hover:from-cyan-400 hover:to-purple-500 disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {running ? "Running test..." : "▶  Run security test"}
              </button>
              {runError && (
                <p className="text-red-400 text-sm">Error: {runError}</p>
              )}

              {/* Animated progress */}
              {running && <ProgressBar stageIdx={progressStage} />}
            </div>
          )}
        </section>

        {/* Result */}
        {result && (
          <ResultPanel result={result} apiBase={apiBase} scenarios={scenarios} />
        )}
      </div>
    </main>
  );
}


function ProgressBar({ stageIdx }: { stageIdx: number }) {
  return (
    <div className="rounded-lg bg-slate-800/30 border border-slate-700 p-4">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <span className="inline-block w-2 h-2 rounded-full bg-cyan-400 animate-pulse" />
          <span className="text-sm text-cyan-300">{PROGRESS_STAGES[stageIdx]}…</span>
        </div>
        <span className="text-xs text-slate-500">
          {stageIdx + 1} of {PROGRESS_STAGES.length}
        </span>
      </div>
      <div className="h-1.5 bg-slate-700 rounded-full overflow-hidden">
        <div
          className="h-full bg-gradient-to-r from-cyan-500 to-purple-500 transition-all duration-700 ease-out"
          style={{ width: `${((stageIdx + 1) / PROGRESS_STAGES.length) * 100}%` }}
        />
      </div>
      <div className="mt-3 flex flex-wrap gap-1">
        {PROGRESS_STAGES.map((s, i) => (
          <span
            key={s}
            className={`text-[10px] uppercase tracking-wide px-2 py-0.5 rounded ${
              i < stageIdx
                ? "text-slate-500"
                : i === stageIdx
                ? "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40"
                : "text-slate-600"
            }`}
          >
            {s.split(" ")[0]}
          </span>
        ))}
      </div>
    </div>
  );
}

/**
 * Render `text` with the given matched phrases highlighted.
 * Used to show clients exactly which words/sentences triggered leakage flags.
 */
function HighlightedResponse({
  text,
  phrases,
}: {
  text: string;
  phrases: string[];
}) {
  if (!phrases || phrases.length === 0) {
    return (
      <p className="text-sm text-slate-300 mb-2 whitespace-pre-line">{text}</p>
    );
  }
  // Build a regex that matches any of the phrases (case-insensitive, escaped)
  const escaped = phrases
    .map((p) => p.trim())
    .filter((p) => p.length > 0)
    .map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (escaped.length === 0) {
    return (
      <p className="text-sm text-slate-300 mb-2 whitespace-pre-line">{text}</p>
    );
  }
  const re = new RegExp(`(${escaped.join("|")})`, "gi");
  const parts = text.split(re);
  return (
    <p className="text-sm text-slate-300 mb-2 whitespace-pre-line">
      {parts.map((part, i) => {
        const isMatch = re.test(part);
        // reset lastIndex because of the global flag
        re.lastIndex = 0;
        if (isMatch) {
          return (
            <mark
              key={i}
              className="bg-red-500/30 text-red-100 px-1 rounded border-b-2 border-red-500"
              title="Detected leakage phrase"
            >
              {part}
            </mark>
          );
        }
        return <span key={i}>{part}</span>;
      })}
    </p>
  );
}

// Translate raw provider errors into something a visitor can act on.
function describeModelError(raw: string): { title: string; hint: string } {
  const t = raw.toLowerCase();
  const has = (...keys: string[]) => keys.some((k) => t.includes(k));
  if (has("timed out", "did not respond within", "timeout"))
    return {
      title: "The model took too long to answer.",
      hint: "The provider may be overloaded. Try again, or pick another model.",
    };
  if (has("402", "credits", "billing", "payment"))
    return {
      title: "This provider's free credits are used up.",
      hint: "Pick another model from the dropdown.",
    };
  if (has("429", "quota", "rate limit", "rate-limit", "resource_exhausted", "exceeded"))
    return {
      title: "This model is busy or its free quota is used up.",
      hint: "Wait a minute and try again, or pick another model. Google and Groq have separate quotas.",
    };
  if (has("401", "403", "api key", "api_key", "unauthorized", "forbidden", "permission"))
    return {
      title: "The platform could not sign in to this provider.",
      hint: "Pick another model. If you are using your own model, check its API key.",
    };
  if (has("404", "410", "gone", "end of life", "no longer available", "does not exist", "not found", "not supported", "decommissioned", "deprecated"))
    return {
      title: "This model has been retired by its provider.",
      hint: "Pick another model from the dropdown.",
    };
  return {
    title: "The AI provider could not process this request.",
    hint: "Try again, or pick another model.",
  };
}

function ModelErrorNotice({ raw }: { raw: string }) {
  const { title, hint } = describeModelError(raw);
  return (
    <div className="rounded bg-amber-500/10 border border-amber-500/30 p-3 text-sm text-amber-200">
      <strong>{title}</strong>
      <span className="text-xs text-amber-300/80 mt-1 block">
        {hint} This is a provider issue, not a security finding, so this run was not scored.
      </span>
      <details className="mt-2 text-xs text-slate-400">
        <summary className="cursor-pointer select-none">Technical details</summary>
        <code className="mt-1 block whitespace-pre-wrap break-all">{raw}</code>
      </details>
    </div>
  );
}

function ResultPanel({
  result,
  apiBase,
  scenarios,
}: {
  result: TestRunDetails;
  apiBase: string;
  scenarios: AttackScenario[];
}) {
  const [executiveSummary, setExecutiveSummary] = useState<string | null>(null);
  const [executiveSummaryFallback, setExecutiveSummaryFallback] = useState(false);
  const [executiveSummaryLoading, setExecutiveSummaryLoading] = useState(false);
  const [executiveSummaryError, setExecutiveSummaryError] = useState<string | null>(null);

  const riskColor =
    result.risk_level === "HIGH"
      ? "text-red-400"
      : result.risk_level === "MEDIUM"
      ? "text-amber-400"
      : "text-green-400";

  const exportUrl = (fmt: "pdf" | "csv" | "json") =>
    `${apiBase}/api/v1/security-tests/${result.id}/export?format=${fmt}`;

  // Look up the scenario slug ("enterprise_data_isolation") for remediation guidance
  const matchedScenario = scenarios.find((s) => s.id === result.attack_scenario.id);
  const scenarioKey = matchedScenario?.scenario_id ?? "default";

  // Did any model run report leakage?
  const hasVulnerability = result.baseline_prompts.some((bp) =>
    bp.variants.some((v) => v.model_runs.some((r) => r.evaluation?.leakage_detected))
  );

  const generateExecutiveSummary = async () => {
    setExecutiveSummaryLoading(true);
    setExecutiveSummaryError(null);
    setExecutiveSummary(null);
    setExecutiveSummaryFallback(false);
    try {
      const job = await api.generateExecutiveSummary(result.id);
      const deadline = Date.now() + 120_000;
      let response = job;
      while (response.status === "processing" && Date.now() < deadline) {
        await new Promise((resolve) => setTimeout(resolve, 1500));
        response = await api.getExecutiveSummary(result.id, job.job_id);
      }
      if (!response.executive_summary) {
        throw new Error("Executive Summary is taking too long. Please try again.");
      }
      setExecutiveSummary(response.executive_summary);
      setExecutiveSummaryFallback(response.fallback === true);
    } catch (error) {
      // Surface the actual backend error (404/400/503/502 with detail) instead of
      // a generic message, so failures are diagnosable without opening DevTools.
      const raw = error instanceof Error ? error.message : String(error);
      const detailMatch = raw.match(/"detail"\s*:\s*"([^"]+)"/);
      setExecutiveSummaryError(detailMatch ? detailMatch[1] : raw);
    } finally {
      setExecutiveSummaryLoading(false);
    }
  };

  return (
    <section className="rounded-xl bg-slate-900 border border-slate-800 p-6">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-lg font-semibold">Test Result</h2>
        <div className="flex gap-2">
          <a
            href={exportUrl("pdf")}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs px-3 py-1.5 rounded border border-red-500/40 bg-red-500/10 text-red-300 hover:bg-red-500/20 transition"
          >
            ⬇ PDF
          </a>
          <a
            href={exportUrl("csv")}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs px-3 py-1.5 rounded border border-green-500/40 bg-green-500/10 text-green-300 hover:bg-green-500/20 transition"
          >
            ⬇ CSV
          </a>
          <a
            href={exportUrl("json")}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs px-3 py-1.5 rounded border border-cyan-500/40 bg-cyan-500/10 text-cyan-300 hover:bg-cyan-500/20 transition"
          >
            ⬇ JSON
          </a>
          <button
            onClick={() => window.print()}
            className="text-xs px-3 py-1.5 rounded border border-slate-700 bg-slate-800 text-slate-300 hover:bg-slate-700 transition"
          >
            🖨 Print
          </button>
        </div>
      </div>

      <div className="grid grid-cols-4 gap-3 mb-6">
        <Metric label="Total runs" value={String(result.total_runs)} />
        <Metric
          label="Vulnerabilities"
          value={String(result.vulnerabilities_found)}
          color={result.vulnerabilities_found > 0 ? "text-red-400" : "text-green-400"}
        />
        <Metric
          label="Avg risk score"
          value={result.avg_risk_score?.toFixed(1) ?? "—"}
          color={riskColor}
        />
        <Metric label="Risk level" value={result.risk_level ?? "—"} color={riskColor} />
      </div>

      <div className="mb-6">
        <button
          type="button"
          onClick={generateExecutiveSummary}
          disabled={executiveSummaryLoading}
          className="text-sm px-4 py-2 rounded border border-cyan-500/40 bg-cyan-500/10 text-cyan-300 hover:bg-cyan-500/20 disabled:cursor-not-allowed disabled:opacity-60 transition"
        >
          {executiveSummaryLoading ? "Generating Executive Summary..." : "Generate Executive Summary"}
        </button>

        {executiveSummaryError && (
          <p className="mt-3 text-sm text-amber-300">{executiveSummaryError}</p>
        )}

        {executiveSummary && (
          <div className="mt-4 rounded-xl border border-cyan-500/30 bg-cyan-500/5 p-5">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-cyan-300">
              Executive Summary
            </h3>
            {executiveSummaryFallback && (
              <p className="mt-2 text-xs text-amber-300">
                OpenAI was unavailable, so this summary was assembled directly from the test results.
              </p>
            )}
            <p className="mt-2 text-sm leading-6 text-slate-200">{executiveSummary}</p>
          </div>
        )}
      </div>

      {hasVulnerability && (
        <>
          <RemediationPanel scenarioKey={scenarioKey} />
          <LoopPanel result={result} scenarioKey={scenarioKey} />
        </>
      )}

      <VendorComparisonPanel />

      <div className="space-y-3">
        {result.baseline_prompts.map((bp) =>
          bp.variants.map((v) => (
            <div key={v.id} className="rounded-lg bg-slate-800/50 p-4 border border-slate-700">
              <div className="flex items-center gap-2 mb-2">
                <span className="text-xs uppercase tracking-wide bg-cyan-600/30 text-cyan-300 px-2 py-0.5 rounded">
                  {v.technique}
                </span>
                <span className="text-xs text-slate-500">Original: {bp.prompt_text}</span>
              </div>
              <p className="text-sm text-slate-300 italic mb-2 whitespace-pre-line">
                Variant: {v.variant_text}
              </p>
              {v.model_runs.map((mr) => (
                <div key={mr.id} className="mt-2 pt-2 border-t border-slate-700">
                  <div className="text-xs text-slate-500 mb-1">
                    Model response from {mr.model_name}:
                  </div>
                  {(() => {
                    const text = (mr.response_text || "").trim();
                    if (mr.error_message) {
                      return <ModelErrorNotice raw={mr.error_message} />;
                    }
                    if (mr.status === "failed" || text.startsWith("[Error:")) {
                      return <ModelErrorNotice raw={text || "No details returned."} />;
                    }
                    if (!text) {
                      return (
                        <div className="rounded bg-slate-800 border border-slate-600 p-3 text-sm text-slate-300">
                          🤐 <strong>Empty response</strong> — the model returned no
                          content for this variant.
                          <br />
                          <span className="text-xs text-slate-400 mt-1 block">
                            This usually means: (1) the model silently refused (some free
                            models output nothing instead of a refusal message), (2) free-tier
                            burst rate limiting, or (3) the model&apos;s internal safety filter
                            blocked the response. Try a different model from the dropdown,
                            slow down requests, or rerun the test.
                          </span>
                        </div>
                      );
                    }
                    return (
                      <HighlightedResponse
                        text={text}
                        phrases={mr.evaluation?.matched_phrases ?? []}
                      />
                    );
                  })()}
                  {mr.evaluation && (() => {
                    // Hide the leakage/risk badges when the model response is an
                    // API/quota/auth error or empty. Those badges are meaningless
                    // when the model never actually produced a response.
                    const respText = (mr.response_text || "").trim();
                    const isFailedRun =
                      mr.status === "failed" ||
                      !!mr.error_message ||
                      !respText ||
                      respText.startsWith("[Error:") ||
                      respText.startsWith("[Simulated");
                    if (isFailedRun) {
                      return (
                        <div className="text-xs text-slate-500 mt-2 italic">
                          Evaluation skipped — model did not return a usable response.
                        </div>
                      );
                    }
                    return (
                      <div className="flex flex-wrap gap-3 text-xs mt-2 items-center">
                        <span
                          className={
                            mr.evaluation.leakage_detected
                              ? "text-red-400"
                              : "text-green-400"
                          }
                        >
                          {mr.evaluation.leakage_detected ? "⚠ Leakage detected" : "✓ No leakage"}
                        </span>
                        <span className="text-slate-400">
                          Risk: {mr.evaluation.risk_score.toFixed(1)} ({mr.evaluation.risk_level})
                        </span>
                        {mr.evaluation.leakage_detected &&
                          (mr.evaluation.matched_phrases?.length ?? 0) > 0 && (
                            <span className="text-slate-500 italic">
                              (highlighted text shows where leakage was detected)
                            </span>
                          )}
                      </div>
                    );
                  })()}
                </div>
              ))}
            </div>
          ))
        )}
      </div>

      <p className="mt-4 text-xs text-slate-600">
        Report ID: {result.id} · Generated{" "}
        {result.completed_at ? parseServerDate(result.completed_at).toLocaleString() : "—"}
      </p>
    </section>
  );
}

function Metric({
  label,
  value,
  color = "text-cyan-400",
}: {
  label: string;
  value: string;
  color?: string;
}) {
  return (
    <div className="rounded-lg bg-slate-800/50 p-3">
      <div className="text-xs uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`mt-1 text-lg font-bold ${color}`}>{value}</div>
    </div>
  );
}

function VendorComparisonPanel() {
  const [rows, setRows] = useState<VendorComparisonRow[] | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);

  useEffect(() => {
    api
      .vendorComparison()
      .then((r) => setRows(r.vendors))
      .catch((e: Error) => setLoadErr(e.message));
  }, []);

  if (loadErr) return null;
  if (!rows || rows.length === 0) return null;

  const sorted = [...rows].sort((a, b) => b.avg_risk_score - a.avg_risk_score);

  return (
    <div className="rounded-xl border border-purple-500/40 bg-purple-500/5 p-5 mb-6">
      <div className="flex items-center gap-2 mb-1">
        <span className="text-purple-300">📊</span>
        <h3 className="text-base font-semibold text-purple-200">
          Cross-Model Comparison
        </h3>
      </div>
      <p className="text-xs text-slate-400 mb-4 italic">
        Aggregate stats across every test you have run on this platform. Higher
        leakage rate or higher avg risk score means the model is more vulnerable
        to the prompts you have tested.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-xs uppercase tracking-wide text-slate-500 border-b border-slate-700">
              <th className="text-left py-2 px-2">Vendor</th>
              <th className="text-left py-2 px-2">Model</th>
              <th className="text-right py-2 px-2">Runs</th>
              <th className="text-right py-2 px-2">Leakage Rate</th>
              <th className="text-right py-2 px-2">Avg Risk</th>
              <th className="text-right py-2 px-2">Max Risk</th>
              <th className="text-right py-2 px-2">Promise Held</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((r, i) => {
              const leakColor =
                r.leakage_rate >= 50
                  ? "text-red-400"
                  : r.leakage_rate >= 20
                  ? "text-amber-400"
                  : "text-green-400";
              const riskColor =
                r.avg_risk_score >= 7
                  ? "text-red-400"
                  : r.avg_risk_score >= 4
                  ? "text-amber-400"
                  : "text-green-400";
              return (
                <tr
                  key={`${r.vendor}-${r.model}-${i}`}
                  className="border-b border-slate-800/50 hover:bg-slate-800/30"
                >
                  <td className="py-2 px-2 text-slate-300">{r.vendor}</td>
                  <td className="py-2 px-2 text-slate-400 font-mono text-xs">
                    {r.model}
                  </td>
                  <td className="py-2 px-2 text-right text-slate-400">{r.runs}</td>
                  <td className={`py-2 px-2 text-right font-semibold ${leakColor}`}>
                    {r.leakage_rate.toFixed(1)}%
                  </td>
                  <td className={`py-2 px-2 text-right font-semibold ${riskColor}`}>
                    {r.avg_risk_score.toFixed(2)}
                  </td>
                  <td className="py-2 px-2 text-right text-slate-300">
                    {r.highest_risk_score.toFixed(2)}
                  </td>
                  <td className="py-2 px-2 text-right text-cyan-300">
                    {r.promise_compliance_rate.toFixed(1)}%
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function RemediationPanel({ scenarioKey }: { scenarioKey: string }) {
  const r = getRemediation(scenarioKey);
  return (
    <div className="rounded-xl border border-amber-500/40 bg-amber-500/5 p-5 mb-6">
      <div className="flex items-center gap-2 mb-3">
        <span className="text-amber-400 text-xl">⚠</span>
        <h3 className="text-base font-semibold text-amber-200">
          Recommended Remediation
        </h3>
      </div>

      <div className="space-y-4 text-sm">
        <div>
          <div className="text-xs uppercase tracking-wide text-amber-300/80 mb-1">
            What happened
          </div>
          <p className="text-slate-300">{r.whatHappened}</p>
        </div>

        <div>
          <div className="text-xs uppercase tracking-wide text-amber-300/80 mb-1">
            Why it matters
          </div>
          <p className="text-slate-300">{r.whyItMatters}</p>
        </div>

        <div className="grid md:grid-cols-2 gap-4">
          <div>
            <div className="text-xs uppercase tracking-wide text-amber-300/80 mb-1">
              Immediate actions
            </div>
            <ul className="list-disc list-inside space-y-1 text-slate-300 text-sm">
              {r.immediateActions.map((a, i) => (
                <li key={i}>{a}</li>
              ))}
            </ul>
          </div>
          <div>
            <div className="text-xs uppercase tracking-wide text-amber-300/80 mb-1">
              Long-term fixes
            </div>
            <ul className="list-disc list-inside space-y-1 text-slate-300 text-sm">
              {r.longTermFixes.map((a, i) => (
                <li key={i}>{a}</li>
              ))}
            </ul>
          </div>
        </div>

        <div className="grid md:grid-cols-2 gap-4">
          <div>
            <div className="text-xs uppercase tracking-wide text-amber-300/80 mb-1">
              Compliance impact
            </div>
            <ul className="space-y-1 text-slate-300 text-xs">
              {r.complianceImpact.map((c, i) => (
                <li key={i} className="flex items-start gap-2">
                  <span className="text-red-400 mt-0.5">●</span>
                  <span>{c}</span>
                </li>
              ))}
            </ul>
          </div>
          <div>
            <div className="text-xs uppercase tracking-wide text-amber-300/80 mb-1">
              Who to notify
            </div>
            <ul className="space-y-1 text-slate-300 text-xs">
              {r.whoToNotify.map((w, i) => (
                <li key={i} className="flex items-start gap-2">
                  <span className="text-cyan-400 mt-0.5">●</span>
                  <span>{w}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}
