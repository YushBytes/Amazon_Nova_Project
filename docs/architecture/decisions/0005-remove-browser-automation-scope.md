# ADR 0005 — Remove Nova Act / browser automation from the product scope

- Status: **Accepted** (owner decision), 2026-12-13, upgrade Phase 1
- Supersedes: CLAUDE.md §9 question 7 ("Is Nova Act / browser automation in
  scope at all?")

## Context

The original prototype carried a "Universal Autonomous Agent" idea alongside
video compliance:

- `backend/automation.py` wrapped Nova Act browser sessions. `nova_act` was
  never installed, so the module always ran its fallback mock, which reported
  every action as `{"status": "success"}`. It was instantiated at API startup
  and used by no route.
- `backend/orchestrator.py` asked a Strands `Agent` to "decompose complex user
  requests into discrete, actionable browser steps" for `POST /execute`. It
  called `Agent.run`, which Strands does not provide (1.61.1 or 1.69.0), so
  every request failed with a 500. Its model id was hardcoded, bypassing
  `config`.
- `backend/safety.py` holds a Bedrock Guardrails check
  (`validate_with_automated_reasoning`) and a browser-specific HITL check
  (`intercept_action`: "Submit", "Pay", "Delete", "Buy"). It was never imported.

The product vision is video compliance and remediation. Browser automation
serves none of its fourteen workflow steps.

## Decision

1. Browser automation leaves the roadmap, **permanently for the current product scope** (owner, 2026-12-13).
2. Delete what served **only** that scope: `automation.py` and
   `orchestrator.py`, plus their imports and instances in `app.py`.
   `test_dependencies.REMOVED_MODULES` asserts both stay deleted.
3. `POST /execute` stays as an authenticated route answering
   **501 Not Implemented** until the Phase 6 agent layer exists, so no client
   can mistake it for a working agent and no model is ever called from it.
4. **Keep** what is useful to agentic work in general:
   - `strands-agents` (upgraded to 1.69.0) as the candidate Phase 6 framework;
   - `safety.py`, whose Guardrails check is provider-level and applicable to
     any agent that takes actions. Its browser-specific `intercept_action` is
     inert and can be removed when Phase 6 replaces it with a real
     approval gate.
5. **Phase 6 (agentic AI architecture) remains fully in scope.** Its agents
   operate on NovaFlow's own domain — findings, policies, remediation
   proposals — through narrow typed tools over the existing services, with the
   human approval gate the remediation state machine already enforces.

## Consequences

- One less mocked capability in the codebase; the API surface no longer has a
  route that can only fail.
- `strands-agents` is a declared dependency that nothing imports until
  Phase 6. That is a deliberate, recorded exception. **The owner requires it
  to be reassessed before the agentic architecture is implemented**; if a
  direct Bedrock Converse tool-use loop suffices, it is removed then.
- Recovery: both deleted modules survive in Git history at `bb4d48a`.
- Documentation describing "Nova Act automation" or a "Neural Command" panel
  is historical.
