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

## Amendment - upgrade Phase 2 (2026-12-14): implemented, different generator

Status: **Accepted and implemented** for the auth and project routes.
`openapi-typescript` (7.13.0, and the 7.0.0-rc) declares
`peerDependencies: typescript ^5.x`; this project uses TypeScript 6.0.3, and
forcing the install would hide a real incompatibility. Instead
`backend/export_api_types.py` (~130 lines, no dependency) converts exactly the
JSON Schema shapes this API emits into `frontend/lib/api/schema.d.ts`: plain
object models (required vs optional fields; `additionalProperties: false`
from `extra="forbid"`), `$ref` to components, arrays, string enums, `anyOf`
unions (nullable fields), scalars, maps, file upload parts (`Blob`) and the
empty "any value" schema (`unknown`, which is exact). **Any other shape raises
`UnsupportedSchema`**, so a new kind of model fails the generator instead of
producing a plausible but wrong type (`backend/tests/test_api_types.py` covers
each supported shape, nine unsupported ones and determinism). It is not a
general OpenAPI compiler and should not grow into one: if the API starts
needing `oneOf`, discriminators or inline nested objects, revisit
`openapi-typescript` once it supports TypeScript 6. The chain is checked twice:
`backend/tests/test_api_types.py` fails when the committed file is stale, and
`Expect<Equals<zod type, generated type>>` in `frontend/lib/api/*.ts` fails
`tsc` when a runtime schema drifts (proven by deleting a field). Generated
types are compile-time only; every response is still validated at runtime.
