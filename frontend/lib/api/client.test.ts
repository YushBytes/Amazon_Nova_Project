import * as z from "@/lib/zod";
import { ApiError, getJson } from "./client";

const schema = z.object({ status: z.string() });
const BASE = "http://api.test";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (error) {
    expect(error).toBeInstanceOf(ApiError);
    return error as ApiError;
  }
  throw new Error("expected the request to fail");
}

afterEach(() => vi.unstubAllGlobals());

describe("getJson", () => {
  it("returns the validated body and status", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ status: "alive" }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getJson("/health/live", { schema, baseUrl: BASE })).resolves.toEqual({
      status: 200,
      data: { status: "alive" },
    });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(String(url)).toBe("http://api.test/health/live");
    expect(init).toMatchObject({ method: "GET", cache: "no-store" });
  });

  it("treats an accepted non-2xx status as an answer, not an error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ status: "not_ready" }, 503)));
    const result = await getJson("/health/ready", {
      schema,
      baseUrl: BASE,
      acceptStatuses: [200, 503],
    });
    expect(result).toEqual({ status: 503, data: { status: "not_ready" } });
  });

  it("reports an unaccepted status as an http error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: "x" }, 500)));
    const error = await failure(getJson("/x", { schema, baseUrl: BASE }));
    expect(error).toMatchObject({ kind: "http", status: 500 });
  });

  it("reports a non-JSON body as an invalid response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>", { status: 200 })));
    const error = await failure(getJson("/x", { schema, baseUrl: BASE }));
    expect(error.kind).toBe("invalid-response");
  });

  it("reports a body of the wrong shape as an invalid response instead of guessing", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ unexpected: true })));
    const error = await failure(getJson("/x", { schema, baseUrl: BASE }));
    expect(error.kind).toBe("invalid-response");
  });

  it("reports a refused connection as a network error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const error = await failure(getJson("/x", { schema, baseUrl: BASE }));
    expect(error.kind).toBe("network");
  });

  function hangingFetch() {
    return vi.fn((_url: URL, init: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init.signal?.addEventListener("abort", () =>
          reject(new DOMException("aborted", "AbortError")),
        );
      });
    });
  }

  it("gives up after the timeout", async () => {
    vi.stubGlobal("fetch", hangingFetch());
    const error = await failure(getJson("/x", { schema, baseUrl: BASE, timeoutMs: 20 }));
    expect(error.kind).toBe("timeout");
  });

  it("distinguishes a caller cancellation from a timeout", async () => {
    vi.stubGlobal("fetch", hangingFetch());
    const controller = new AbortController();
    const pending = getJson("/x", { schema, baseUrl: BASE, signal: controller.signal });
    controller.abort();
    const error = await failure(pending);
    expect(error.kind).toBe("aborted");
  });

  describe("in a browser without AbortSignal.any (Chrome < 116, Safari < 17.4)", () => {
    // Next.js 16 supports Chrome 111+ and Safari 16.4+, so the fallback matters.
    const original = AbortSignal.any;
    beforeEach(() => {
      // @ts-expect-error - simulating an older browser
      delete AbortSignal.any;
    });
    afterEach(() => {
      AbortSignal.any = original;
    });

    it("still times out", async () => {
      vi.stubGlobal("fetch", hangingFetch());
      const error = await failure(getJson("/x", { schema, baseUrl: BASE, timeoutMs: 20 }));
      expect(error.kind).toBe("timeout");
    });

    it("still honours a caller cancellation", async () => {
      vi.stubGlobal("fetch", hangingFetch());
      const controller = new AbortController();
      const pending = getJson("/x", { schema, baseUrl: BASE, signal: controller.signal });
      controller.abort();
      expect((await failure(pending)).kind).toBe("aborted");
    });
  });

  it("never puts the request URL in an error message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const error = await failure(
      getJson("/uploads/vid.mp4?access_token=SECRET", { schema, baseUrl: BASE }),
    );
    expect(error.message).not.toMatch(/SECRET|api\.test|uploads/);
  });
});
