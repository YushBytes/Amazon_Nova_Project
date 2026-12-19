"""Reproducible local load measurement (upgrade Phase 11).

    python loadcheck.py --base http://localhost:8000 --requests 400 --concurrency 1,20

Signs up a throwaway account, creates a project, then measures p50/p95/p99
latency and errors for representative authenticated reads. It measures THIS
host and THIS configuration only; results must not be extrapolated to
production scale. Never point it at a production deployment.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import time
import uuid

import httpx


def pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))] * 1000


async def measure(client: httpx.AsyncClient, path: str, total: int, concurrency: int) -> dict:
    latencies: list[float] = []
    errors = 0
    sem = asyncio.Semaphore(concurrency)

    async def one():
        nonlocal errors
        async with sem:
            t0 = time.perf_counter()
            r = await client.get(path)
            latencies.append(time.perf_counter() - t0)
            if r.status_code >= 500:
                errors += 1

    t_start = time.perf_counter()
    await asyncio.gather(*(one() for _ in range(total)))
    wall = time.perf_counter() - t_start
    return {"path": path.split("?")[0], "concurrency": concurrency, "n": total,
            "p50_ms": round(pct(latencies, .5), 1), "p95_ms": round(pct(latencies, .95), 1),
            "p99_ms": round(pct(latencies, .99), 1), "max_ms": round(max(latencies) * 1000, 1),
            "mean_ms": round(statistics.mean(latencies) * 1000, 1),
            "throughput_rps": round(total / wall, 1), "server_errors": errors}


async def main(base: str, total: int, levels: list[int]) -> None:
    origin = "http://localhost:3000"
    async with httpx.AsyncClient(base_url=base, timeout=30, headers={"Origin": origin}) as client:
        email = f"load-{uuid.uuid4().hex[:8]}@example.com"
        r = await client.post("/auth/signup", json={"email": email, "password": "a long load-test passphrase",
                                                    "display_name": "Load"})
        r.raise_for_status()
        csrf = r.json()["csrf_token"]
        client.headers["X-CSRF-Token"] = csrf
        pid = (await client.post("/projects", json={"name": "Load"})).json()["project_id"]
        paths = ["/health/live", "/auth/session", "/projects?lifecycle=active&scope=owned&sort=updated",
                 f"/projects/{pid}/videos", f"/projects/{pid}/analytics", "/policies"]
        for level in levels:
            for path in paths:
                print(await measure(client, path, total, level))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--requests", type=int, default=400)
    parser.add_argument("--concurrency", default="1,20")
    args = parser.parse_args()
    asyncio.run(main(args.base, args.requests, [int(x) for x in args.concurrency.split(",")]))
