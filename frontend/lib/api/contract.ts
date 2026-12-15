/**
 * Compile-time proof that a runtime Zod schema and the generated API type
 * (schema.d.ts, from the backend's Pydantic models) describe the same shape.
 * `npm run typecheck` fails if either side drifts: `Expect` only accepts
 * `true`. Runtime validation still happens on every response; this only stops
 * the two definitions diverging.
 */
export type Equals<A, B> =
  (<T>() => T extends A ? 1 : 2) extends <T>() => T extends B ? 1 : 2 ? true : false;

export type Expect<T extends true> = T;
