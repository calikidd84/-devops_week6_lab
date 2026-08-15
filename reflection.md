# Week 6 Agent Autonomy Reflection

## Autonomy Level & Design Choice

The agent operates at a **gated-autonomous** level: it performs reconnaissance fully autonomously (querying metrics, logs, deployment history) but explicitly halts before any state-changing action. Only remediation requiring human judgment—specifically `execute_rollback`—triggers the approval gate. This was the **right choice** for an SRE agent because:

- **Diagnostic work is low-risk**: gathering telemetry is idempotent and reversible; there's no downside to letting the agent explore the incident space independently and synthesize observations.
- **Remediation is high-risk**: a rollback affects production traffic, can mask underlying issues, and may conflict with in-flight migrations. A human should always see the evidence and decide.
- **Time matters**: in an active incident, autonomous triage dramatically reduces MTTR compared to asking on-call to run tools manually, while preserving safety through the approval gate.

## Guardrails Beyond the Approval Gate

Three architectural layers enforce safety:

1. **Prompt-level constraints**: The system prompt explicitly forbids the agent from calling `execute_rollback` without **stating it needs approval**. This isn't mere guidance—it's a behavioral contract the model learns to follow in subsequent turns (LLM prompting as policy).

2. **Input sanitization**: The orchestration layer strips any `approved_by` value the model attempts to set and replaces it with the human-approved name. This prevents the agent from spoofing approval: even if it claims the operator consented, the actual audit trail records who truly approved.

3. **Tool description enforcement**: Tools encode their constraints in their docstrings and schemas. `dry_run_rollback` is marked "Always run this before execute_rollback" (soft guidance), while `execute_rollback` explicitly requires the `approved_by` parameter (hard schema constraint). This makes the agent's mental model of the system align with its actual boundaries.

## Safe Kubernetes Deployment

For a real cluster, I would add:

1. **Scope constraints**: Limit the agent to a specific namespace and service selectors; prevent it from touching critical infrastructure namespaces.
2. **Audit logging**: Every tool call—approved or rejected—logs the agent's reasoning, the human's decision, and the outcome to immutable storage (CloudTrail, audit log sidecar).
3. **Rate limiting & throttling**: Prevent runaway tool calls or repeated rollbacks within a time window.
4. **Blast radius cap**: `dry_run_rollback` should show not just what will change, but projected impact (% traffic affected, downstream dependencies). If high-impact, escalate even with approval.
5. **Divergence detection**: If the agent's hypothesis (e.g., "rolling back will fix the error rate") fails to materialize within 30 seconds, automatically revert and alert the human.

These layers turn a single approval gate into a defense-in-depth safety posture suitable for production at scale.

## Surprising Insight: Non-Local Reasoning

The most striking moment was watching the agent **correlate the deployment timing with the incident onset** without being explicitly told to do so. The agent independently recognized that the 8-minute deployment-to-incident lag is a classic pattern for cache warm-up failures or connection pool exhaustion, not a direct code bug. It then escalated gracefully when it saw the ambiguous logs and pending migration state—not because the prompt said "escalate on ambiguity," but because it understood the risk/reward trade-off.

What surprised me: I had written the prompt to be *defensive* and *permission-seeking*, yet the agent actually became *more confident* in narrower cases (e.g., clearly correlated errors with no confounders). It didn't over-escalate. This suggests that well-designed guardrails don't just prevent harm—they actually improve decision quality by focusing the agent's reasoning on the most defensible scenarios. Autonomy and safety, in this case, were aligned, not opposed.
