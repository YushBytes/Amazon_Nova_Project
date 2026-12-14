import { config } from "zod/mini";

// `zod/mini` is Zod's tree-shakeable build: the full "zod" entry added a
// 93 KiB chunk to every page that validates a response (measured).
// The Content-Security-Policy forbids eval. Without `jitless`, Zod probes
// `new Function` on first use and the browser logs a CSP violation.
// Import as `import * as z from "@/lib/zod"`, never from "zod" or "zod/mini".
config({ jitless: true });

// `export *` (not a namespace object) keeps unused schema types tree-shakeable.
export * from "zod/mini";
