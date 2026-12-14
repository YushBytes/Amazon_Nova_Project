# ADR 0001 — Keep the backend a Python modular monolith

- Status: **Accepted** (records the existing architecture), 2026-12-13
- Context: upgrade Phase 1 audit

## Context

The backend is one FastAPI codebase run as two processes (API, worker) from
one image, with MongoDB as the durable job queue, S3 for media, DynamoDB for
frame results and projects, and Bedrock for analysis. It has 1,247 tests,
93% coverage, real-MongoDB and real-FFmpeg integration tests, and no import
cycles (Graphify AST pass). The upgrade roadmap adds policy, RAG, agents and
multimodal analysis.

## Decision

Keep one Python codebase. New capabilities (policy engine, retrieval, agents)
are **modules** inside it with explicit interfaces, reusing the existing state
machines, ownership check, `aws_clients` and `config`. Processes are added only
when a workload has a different scaling or runtime shape (the worker is the
precedent). No microservices, no new queue service.

## Alternatives

- **Split into services** (ingestion, analysis, remediation). Rejected: no
  team or scaling boundary justifies it; it would duplicate auth, ownership and
  config, and add network failure modes to a system that has not yet run
  against real AWS once.
- **Rewrite in another stack.** Rejected: CLAUDE.md §6 rule 3 (preserve
  working behaviour).

## Consequences

- One deployable image; deployment target decided separately (open D5,
  recommendation ECS Fargate with two services).
- Module boundaries must be policed in review, since nothing enforces them.
