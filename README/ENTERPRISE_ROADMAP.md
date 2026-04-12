# Kitsa 9/10 Enterprise Roadmap

## Summary
Build Kitsa into a submission-supporting SaaS for biotech sponsors over 12–18 months by prioritizing reliability, governance, and traceability before broader feature expansion. Keep the current platform strengths, but reshape the architecture where needed around one principle: every agent decision, tool invocation, document mutation, and reviewer action must be explicit, typed, scoped, replayable, and auditable.

The target end state is:
- a contract-driven agent platform with startup-validated configs and stable identifiers
- a deterministic document-generation pipeline with human-reviewable traceability
- enterprise-grade workflow, audit, and access controls for regulated authoring
- production observability, failure isolation, and deployment safety
- evidence and operating controls strong enough for sponsor QA, security, and procurement review

## Target Architecture And Major Changes
### 1. Harden the control plane first
- Replace best-effort prompt/config/runtime coupling with a versioned capability registry that is validated at startup.
- Treat agent, tool, planner, and pipeline contracts as typed interfaces, not conventions.
- Require stable identifiers through planning and execution:
  - planner outputs must carry `section_id` and canonical section metadata
  - generation and validation tasks must carry stable `job_scope`, `deliverable_id`, `conversation_id`, and actor metadata
  - all patch/apply operations must target explicit section identities, never free-form names alone
- Add actor and scope fields to durable job state so every run is attributable and permission-checkable.
- Split orchestration concerns cleanly:
  - conversational orchestration
  - durable job execution
  - document mutation engine
  - audit/event bus
- Default redesign direction: keep current chat and pipeline model, but add a formal execution layer with typed run manifests and strict state transitions.

### 2. Make generation and validation deterministic enough for regulated workflows
- Introduce a canonical run manifest for every generation and validation job:
  - inputs used
  - prompt/capability versions
  - attached evidence/documents
  - planner outputs
  - reviewer decisions
  - document outputs and diffs
- Replace ambiguous section matching with explicit document-assembly contracts.
- Upgrade existing-doc patching into a true selective-diff engine:
  - confirmed section scope only
  - preserved untouched sections by default
  - explicit before/after diff artifacts
- Make citation handling first-class:
  - every generated claim references evidence, guidance, or is flagged unresolved
  - citations persist in structured output, not only inline text
- Add validation report normalization:
  - stable finding IDs
  - dedup rules
  - severity taxonomy
  - remediation status lifecycle
- Add regression datasets for protocol, CSR, synopsis, and validation benchmarks, and require no-release quality gates on them.

### 3. Add enterprise workflow and governance
- Move from "agent can do work" to "agent can propose work within governed workflow."
- Add explicit reviewer workflow states for generated outputs:
  - draft
  - ai-generated
  - under-review
  - approved
  - superseded
- Add document-level and section-level approval trails with who approved what, when, and from which run.
- Add policy controls for enterprise admins:
  - which agents/tools are enabled per org
  - which documents can be used as evidence
  - whether external retrieval is allowed
  - human-approval requirements before publish/export
- Add red-team and safety policy enforcement for generation and validation prompts, including prohibited behaviors and escalation paths.
- Add formal audit log coverage for:
  - prompt version changes
  - capability changes
  - job creation/resume/cancel
  - reviewer decisions
  - export/download events
  - permission changes

### 4. Build production-grade observability and operability
- Standardize every chat and pipeline event on one envelope:
  - `run_id`, `job_id`, `turn_id`, `event_type`, `seq`, `timestamp`, `actor`, `causation_id`
- Add metrics and dashboards for:
  - job success/failure by stage
  - stuck job rate
  - replay/reconnect correctness
  - token and model cost by capability
  - citation coverage
  - validation finding distributions
  - review turnaround
- Add alerting for:
  - failed jobs
  - replay inconsistencies
  - permission denials on critical paths
  - unexpected prompt/capability drift
  - S3/document patch failures
- Add release safety:
  - staged environment parity
  - migration safety checks
  - canary deploys for orchestrator and pipeline changes
  - rollback playbooks for capability and prompt regressions

### 5. Add enterprise readiness layers
- Security:
  - tighten job and document scoping to user/org/deliverable permissions everywhere
  - enforce least-privilege access on every job/status/resume/export path
  - add stronger secrets and outbound dependency inventory
- Integration:
  - support clean ingest/export interfaces for sponsor document systems, trial metadata, and submission repositories
  - expose stable APIs for job status, findings, and document provenance
- Compliance readiness:
  - produce validation evidence packages for core workflows
  - maintain traceability from input evidence to generated text to approved output
  - add change-control discipline for prompts, tools, and models
- Customer trust:
  - admin-facing system status, run history, audit export, and evidence pack download
  - documented model usage and fallback behavior by workflow

## Public Interfaces And Data Model Changes
- Add versioned typed planner outputs for generation and validation with stable IDs, especially `section_id`.
- Expand durable job models to include actor, scope, capability version, run manifest reference, and approval context.
- Introduce a unified event schema shared by chat streaming and pipeline streaming.
- Add structured citation payloads and structured diff payloads to generated outputs and validation findings.
- Add approval and audit interfaces for document and section lifecycle transitions.
- Keep current websocket and chat UX concepts, but evolve payloads to versioned envelopes rather than ad hoc event shapes.

## Delivery Plan
### Phase 1: Trustworthy core platform
- Lock contracts between prompts, seeded config, and runtime registration.
- Fix all identity ambiguity in planning, patching, and job access.
- Add startup validation, stricter permission scoping, and run-manifest persistence.
- Add golden-path tests for protocol generation, existing-doc patching, validation, resume, and replay.

### Phase 2: Deterministic document engine
- Upgrade document assembly, patching, citation persistence, and validation finding normalization.
- Add benchmark datasets and release gates for document quality and traceability.
- Add explicit diff and evidence artifacts for every generated or patched output.

### Phase 3: Enterprise workflow and admin controls
- Add governed approval workflow, org-level capability policies, audit exports, and review lifecycle.
- Add document and section provenance views for reviewers and admins.

### Phase 4: Operations, integrations, and readiness
- Add full observability, alerting, deployment controls, external integrations, and validation evidence packages.
- Prepare enterprise onboarding package: architecture, security, audit, validation, and operating model documentation.

## Test Plan
- Contract tests:
  - seeded agent/tool config matches runtime registrations and prompt expectations
  - startup fails on name/category/output mismatch
- Permission and isolation tests:
  - no raw job access across orgs/users/deliverables
  - resume, status, export, and audit operations are scope-checked
- Pipeline correctness tests:
  - new-doc generation preserves `copy_from_db` content
  - existing-doc patching updates only confirmed sections
  - validation plan and findings are reproducible from the same manifest inputs
- Streaming and replay tests:
  - reconnect during active chat turn restores correct ordered state without duplication
  - reconnect during pipeline stage replays progress consistently
- Traceability tests:
  - every generated section carries evidence or unresolved markers
  - every approved output can be traced back to exact run inputs and capability versions
- Operational tests:
  - stuck job detection
  - safe cancel/resume
  - stage retry behavior
  - deploy rollback of prompt/capability regressions

## Assumptions And Defaults
- Focus is the regulatory document platform only, not site-selection or unrelated product areas.
- Primary buyer is biotech sponsors; CRO and pharma-enterprise needs are considered later unless they improve sponsor-grade governance.
- Target state is submission-supporting SaaS with strong auditability and review controls, not a formal fully validated GxP platform on day one.
- Major redesigns are allowed, but the roadmap keeps the current hybrid chat-plus-pipeline model and improves it rather than replacing it wholesale.
- Reliability and governance are the first gate; document quality and workflow expansion are built on top of that foundation.
