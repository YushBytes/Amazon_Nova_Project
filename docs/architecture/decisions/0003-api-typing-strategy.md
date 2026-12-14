# ADR 0003 — API types: backend-owned schemas, generated per vertical slice

- Status: **Proposed**, 2026-12-13 (decided at Checkpoint A)

## Context

The new frontend needs typed API responses. The backend's OpenAPI document
(3.1.0) declares a `response_model` for only 7 of 32 operations and no error
responses, so a generator run today would emit `unknown` for most routes.
Hand-maintaining TypeScript copies of every response would create a second
schema that drifts.

## Decision

1. Phase 1 consumes only the three health endpoints. Their response types are
   hand-written and **validated at runtime** in the API client; a body that
   does not match is surfaced as an error state.
2. From Phase 2, each vertical slice that brings a route into the UI first adds
   a Pydantic `response_model` (and documented error responses) to that route,
   then regenerates `frontend/lib/api/schema.d.ts` from `/openapi.json` with
   `openapi-typescript` (dev dependency, zero runtime cost). The generated file
   is committed; CI fails if regenerating it changes it.

## Alternatives

- Generate now from the current document — rejected, mostly `unknown`.
- Hand-write all types — rejected, duplicate schema.
- tRPC / GraphQL — rejected, replaces a working REST API.

## Consequences

Backend changes in Phase 2+ include `response_model` additions; these are
additive (FastAPI filters output to the model, so a test per route must assert
no field the UI uses is dropped).
