"""Fixed-concurrency load test for the local Compose stack (synthetic data only).

Targets three primary read endpoints and one write path (operational event ingestion). Uses httpx with asyncio and a
semaphore, so the number of in-flight requests is fixed at --concurrency. Results are a LOCAL SINGLE-HOST measurement
(client and server share one machine and Docker Desktop VM) and must be labelled that way.

Usage (stack must be up):
    python3 scripts/load_test.py --base http://localhost:8044 --requests 200 --concurrency 10

Exit code is 0 when every endpoint completed with an error rate under --max-error-rate, otherwise 1.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx

READ_PATHS = ["/v1/operations/board", "/v1/resources/availability", "/v1/incidents"]
WRITE_PATH = "/v1/operations/events"


@dataclass
class EndpointStats:
    name: str
    latencies_ms: list[float] = field(default_factory=list)
    ok: int = 0
    rate_limited: int = 0
    errors: int = 0
    status_counts: dict[int, int] = field(default_factory=dict)
    transport_errors: dict[str, int] = field(default_factory=dict)

    def record(self, status: int | None, elapsed_ms: float, exc_name: str | None = None) -> None:
        self.latencies_ms.append(elapsed_ms)
        if status is None:
            self.errors += 1
            key = exc_name or "unknown"
            self.transport_errors[key] = self.transport_errors.get(key, 0) + 1
            return
        self.status_counts[status] = self.status_counts.get(status, 0) + 1
        if 200 <= status < 300:
            self.ok += 1
        elif status == 429:
            self.rate_limited += 1
        else:
            self.errors += 1

    def summary(self) -> dict:
        total = len(self.latencies_ms)
        lat = sorted(self.latencies_ms)

        def pct(p: float) -> float:
            if not lat:
                return 0.0
            idx = min(len(lat) - 1, max(0, int(round(p * (len(lat) - 1)))))
            return round(lat[idx], 2)

        return {
            "endpoint": self.name,
            "requests": total,
            "ok": self.ok,
            "rate_limited_429": self.rate_limited,
            "errors": self.errors,
            "error_rate": round((self.errors + self.rate_limited) / total, 4) if total else 0.0,
            "p50_ms": pct(0.50),
            "p95_ms": pct(0.95),
            "p99_ms": pct(0.99),
            "mean_ms": round(statistics.fmean(lat), 2) if lat else 0.0,
            "status_counts": {str(k): v for k, v in sorted(self.status_counts.items())},
            "transport_errors": dict(sorted(self.transport_errors.items())),
        }


async def _token(client: httpx.AsyncClient, base: str, role: str) -> str:
    resp = await client.post(f"{base}/v1/auth/dev-token", json={"role": role})
    resp.raise_for_status()
    return resp.json()["access_token"]


async def _one(client: httpx.AsyncClient, sem: asyncio.Semaphore, stats: EndpointStats, method: str, url: str,
               headers: dict, json_body: dict | None) -> None:
    async with sem:
        started = time.perf_counter()
        try:
            resp = await client.request(method, url, headers=headers, json=json_body)
            status: int | None = resp.status_code
            exc_name = None
        except httpx.HTTPError as exc:
            status, exc_name = None, type(exc).__name__
        stats.record(status, (time.perf_counter() - started) * 1000, exc_name)


def _event_body() -> dict:
    return {
        "event_type": "BED_STATUS",
        "event_time": datetime.now(UTC).isoformat(),
        "source": "LOAD-TEST-sandbox",
        "payload": {"bed_code": "ED-R-03", "status": "AVAILABLE"},
    }


async def run(base: str, requests: int, concurrency: int, timeout: float) -> dict:
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
        token = await _token(client, base, "ed_coordinator")
        auth = {"authorization": f"Bearer {token}"}
        sem = asyncio.Semaphore(concurrency)
        results: list[EndpointStats] = []
        for path in READ_PATHS:
            stats = EndpointStats(name=f"GET {path}")
            results.append(stats)
            await asyncio.gather(*(_one(client, sem, stats, "GET", base + path, auth, None) for _ in range(requests)))
        write = EndpointStats(name=f"POST {WRITE_PATH}")
        results.append(write)
        await asyncio.gather(*(
            _one(client, sem, write, "POST", base + WRITE_PATH,
                 {**auth, "idempotency-key": str(uuid.uuid4())}, _event_body())
            for _ in range(requests)
        ))
    return {
        "measurement": "local single-host (client and server on one machine, Docker Desktop); not a production benchmark",
        "base": base,
        "requests_per_endpoint": requests,
        "concurrency": concurrency,
        "endpoints": [s.summary() for s in results],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://localhost:8044")
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--max-error-rate", type=float, default=0.01)
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()
    report = asyncio.run(run(args.base.rstrip("/"), args.requests, args.concurrency, args.timeout))
    print(json.dumps(report, indent=2))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    worst = max(e["error_rate"] for e in report["endpoints"])
    return 0 if worst <= args.max_error_rate else 1


if __name__ == "__main__":
    sys.exit(main())
