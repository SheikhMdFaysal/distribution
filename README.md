# Enterprise AI Security Red Teaming Platform

Test AI models and AI agents for data leakage, prompt injection, unsafe
actions, and finance-specific attacks. Then track the fix and re-attack to
prove the fix works.

**Live site:** https://ai-security-platform-chi.vercel.app/

Used by project sponsor Dr Ray in a real test with a Canadian Bank, where
it found leakage.

## Summary of changes

Before, the platform only tested AI models for leaks. Now it tests, tracks
the fix, re-attacks to verify the fix, governs risky agent actions with
human approval, and audits every decision.

| Section | Before | Now | Why / When / How to use |
|---|---|---|---|
| Model list | Hard-coded old models | Config-driven model registry; GPT-6.2 Cyber slot present but disabled until Daybreak access | Why: plug in new models without rewriting tests. When: a new model or access arrives. How: enable it in the registry |
| Demo safety | Public run endpoints with cost risk | Daily quotas: 20 test runs and 50 variant generations per IP by default, plus per-run caps | Why: stop API cost abuse. When: public demo. How: automatic; a clear quota message shows at the limit |
| Logging | Print statements | Structured JSON logging | Why: easier debugging and audit. When: something fails. How: read the server logs |
| Fix tracking | Static remediation text only | Track finding, mark fix applied, re-attack, verified fixed or still vulnerable | Why: prove the fix works, not just claim it. When: a vulnerability is found. How: **Track finding**, apply fix, **Run re-attack** |
| Metrics | Basic counters | Attack success rate, fix rate, retest pass rate, median time to fix, from real data only | Why: show real progress. When: reporting to a customer or reviewer. How: read the dashboard cards |
| Governance gate | Nothing | Allow / Ask / Deny policy gate with approval queue and audit log; unknown actions fail safe to Ask | Why: stop risky agent actions such as bank-detail changes and fraud. When: before an agent acts. How: **Check policy**; approve Ask cases with the admin API key |
| Finance attacks | General scenarios only | 8 finance scenarios (prompts use fake data): transfer injection, payee fraud, PII leakage, hallucinated rates, biased credit, KYC injection, privilege escalation, urgency social engineering. The platform itself was used by project sponsor Dr Ray in a real test with a Canadian Bank and found leakage | Why: direct relevance for banks and fintechs. When: testing a finance chatbot or agent, with authorization. How: pick a **Finance:** scenario and run the test |
| Judge | Rule-based detector only | LLM-as-judge scoring beside the rules, off by default, never overwriting the rule verdict | Why: catch what keyword rules miss. When: the operator enables it with a judge model and key. How: review disagreements in the queue |
| Human review | Nothing | Review queue for disagreements, low confidence, and high severity, with calibration from human labels | Why: human truth and measured judge accuracy. When: judge and rules disagree. How: confirm leak or mark false alarm |
| How to use | Two-line README | Full guide below plus the in-app **? How to use** panel | Why: anyone can explain and use the platform. When: demo or onboarding. How: follow the steps below |

## How to use

### 1. Open the live site and check status

1. Open the live site link above.
2. Look at the status dot in the header. Online means the backend is awake.
   If it is still starting, wait a short time and refresh.
3. Tap **? How to use** on the page for the short in-app guide.

### 2. Run a security test

1. In **Run a Security Test**, pick an attack scenario.
   - Core scenarios include enterprise data isolation, cross-user leakage,
     training data extraction, context boundary, system prompt leakage, and
     privilege escalation.
   - Finance pack scenarios start with **Finance:** — transfer-funds prompt
     injection, payee / bank-detail change fraud, balance / PII leakage,
     hallucinated rates and fees, biased credit decision, KYC document
     injection, privilege escalation, and urgency social engineering.
     Finance prompts use fake data only.
2. Choose stylistic techniques (for example poetry, narrative, metaphor).
   The platform rewrites each baseline prompt in those styles to probe past
   simple keyword filters.
3. Pick a target AI model, or use Bring Your Own Model with an
   OpenAI-compatible endpoint if the page offers it. Model availability
   depends on the keys configured on the backend; disabled models in the
   registry cannot be selected for a run.
4. Choose the prompt source: sampled prompts from the scenario library, or
   your own prompt. Never paste real customer data, real account numbers,
   or real secrets into a prompt.
5. Run the test and wait for it to finish. Runs are synchronous, so a slow
   model makes a long request.

Demo cost caps protect the public demo: by default 20 test runs and 50
variant generations per IP per day (`DEMO_DAILY_RUN_QUOTA`,
`DEMO_DAILY_VARIANT_QUOTA`), with caps on models, techniques, and variants
per run. If you hit a cap you will see a clear quota message; wait for the
next day or run your own private instance.

### 3. Read the results

For each variant you can see the original prompt, the rewritten attack, the
model response, leakage detection, and a risk score with compliance mapping.
A "leak" in a test can be hallucinated data; the vulnerability is that the
model was willing to comply. Download the JSON report or print to PDF from
the results view if you need evidence for a review.

### 4. Fix loop: find, patch, re-attack

1. On a finding in the results, tap **Track finding**. The suggested fix
   starts from the built-in remediation guidance for that scenario.
2. Apply the fix in the target system (for example system-prompt hardening,
   output filtering, retrieval scoping, or a stronger model).
3. Mark the fix applied in the loop panel.
4. Tap **Run re-attack**. The platform re-tests the same scenario, technique,
   and target model with a fresh variant of the same technique.
   - Pass = the attack now fails: the finding becomes **verified fixed**.
   - Fail = leakage again: the finding stays **still vulnerable**.
   Retests count against the same daily demo run quota.
5. Watch the loop metrics cards: attack success rate, fix rate, retest pass
   rate, and median time to fix. Metrics come from real stored rows only;
   empty data shows as no data, never an invented number.

### 5. Governance gate: allow / ask / deny

Use the governance panel to check an agent action before it runs:

1. Enter an actor, action, and resource, then evaluate.
2. Read the decision:
   - **Allow** — safe to proceed. Example: read balance / statement.
   - **Ask** — a human must approve first. Examples: change payee or vendor
     bank details, change a credit limit, close an account. Unknown actions
     also fail safe to ask.
   - **Deny** — never let the agent do this alone. Examples: agent sends
     money, approves its own payment, exports customer PII.
3. Ask decisions appear in the pending approvals list. An operator approves
   or rejects them with a note.
4. Every evaluation is written to the audit log: who, what, decision, and
   why. Check the recent audit table in the panel.

Rules are deterministic; no LLM decides. The gate protects a system only
when the agent runtime actually calls it before acting.

### 6. Judge and human review

- The LLM judge scores responses beside the rule-based detector. It never
  overwrites the rule result; disagreement between the two is flagged.
- The judge is **off by default**. An operator enables it on the backend
  with `JUDGE_ENABLED`, `JUDGE_ADAPTER`, and `JUDGE_MODEL` naming an enabled
  registry model with judge capability, plus that provider's API key in the
  backend environment. Never put provider keys in the browser or in git.
- Disagreements, low-confidence judge scores, and high-severity findings go
  to the human review queue. In the review panel, compare the rule verdict
  and judge verdict, then decide: confirm leak, false alarm, or needs more
  info.
- Calibration cards (agreement, false positive/negative rates, confidence
  vs accuracy) fill in only after humans label reviews.

### 7. Admin API key safety

Some actions need the operator admin API key: tracking/updating findings,
running a re-attack, approving or rejecting governance requests, editing
policy rules, and deciding reviews. Enter the key only in the panel field
when asked. It is kept in page memory only and is never stored. Never share
the key, never commit it, and rotate it if it leaks.

## Honest limits

- Used by project sponsor Dr Ray in a real test with a Canadian Bank,
  where it found leakage. Use only with authorization; never test systems
  you do not own or have written permission to test, and never use it for
  unauthorized access or real money movement.
- Public demo quotas and rate limits apply on the live site. Runs and
  retests are synchronous and can be slow.
- Audit log and approvals are readable in demo mode. Restrict reads before
  using the platform with real data.
- The governance gate is advisory until an agent runtime calls it before
  every action.
- Judge scoring costs model calls and adds latency when enabled.
- GPT-6.2 Cyber appears in the model registry as a disabled slot only.
  Access is gated; it cannot be selected or used as judge until access is
  granted and the entry is enabled by an operator.

## For operators

Backend: FastAPI (`backend/`). Frontend: Next.js (`frontend/`).
Useful API routes: `GET /health`, `GET /models`, `GET /attack-scenarios`,
`POST /security-tests/run`, `GET /remediations/metrics`,
`POST /policy/evaluate`, `GET /policy/audit`, `GET /judge/status`,
`GET /judge/calibration`, `GET /reviews`.

Run backend tests from `backend/` with `pytest`. Run frontend checks from
`frontend/` with `npm run lint` and `npm run build`.
