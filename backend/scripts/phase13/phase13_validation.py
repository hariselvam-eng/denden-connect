
from __future__ import annotations

import asyncio
import json
import os
import statistics
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
import websockets


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

BASE_URL = os.getenv("DEN_DEN_BASE_URL", "http://localhost:8000").rstrip("/")
API_PREFIX = "/api/v1"

IDENTIFIER = os.getenv("DEN_DEN_IDENTIFIER", "")
PASSWORD = os.getenv("DEN_DEN_PASSWORD", "")
CONVERSATION_ID = os.getenv("DEN_DEN_CONVERSATION_ID", "")

# Explicit opt-in: sending creates a real persisted message.
ENABLE_WS_SEND = os.getenv("DEN_DEN_WS_SEND", "0") == "1"

# Optional recovery cursor: UUID of the last message received.
LAST_RECEIVED_MESSAGE_ID = os.getenv(
    "DEN_DEN_LAST_RECEIVED_MESSAGE_ID", ""
)

HTTP_CONCURRENCY = int(os.getenv("DEN_DEN_HTTP_CONCURRENCY", "20"))
HTTP_REQUESTS = int(os.getenv("DEN_DEN_HTTP_REQUESTS", "100"))

REPORT_DIR = Path("reports/phase13")
REPORT_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------
# Report structure
# ---------------------------------------------------------

results = {
    "started_at": datetime.now(timezone.utc).isoformat(),
    "base_url": BASE_URL,
    "checks": {},
    "benchmarks": {},
    "notes": [],
}


def record(name: str, status: str, details=None):
    results["checks"][name] = {
        "status": status,
        "details": details or {},
    }
    print(f"[{status}] {name}")


def percentile(values: list[float], p: float):
    if not values:
        return None

    ordered = sorted(values)
    index = round((len(ordered) - 1) * p)
    return round(ordered[index], 2)


def summarize_latencies(values: list[float]):
    if not values:
        return {
            "count": 0,
            "p50_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "min_ms": None,
            "max_ms": None,
            "mean_ms": None,
        }

    return {
        "count": len(values),
        "p50_ms": percentile(values, 0.50),
        "p95_ms": percentile(values, 0.95),
        "p99_ms": percentile(values, 0.99),
        "min_ms": round(min(values), 2),
        "max_ms": round(max(values), 2),
        "mean_ms": round(statistics.mean(values), 2),
    }


# ---------------------------------------------------------
# HTTP health and authentication
# ---------------------------------------------------------

async def check_health(client: httpx.AsyncClient):
    started = time.perf_counter()

    try:
        response = await client.get("/health")
        elapsed = (time.perf_counter() - started) * 1000

        if response.status_code == 200:
            record(
                "api_health",
                "PASS",
                {
                    "status_code": response.status_code,
                    "latency_ms": round(elapsed, 2),
                },
            )
            return True

        record(
            "api_health",
            "FAIL",
            {
                "status_code": response.status_code,
                "body": response.text[:300],
            },
        )

    except Exception as exc:
        record("api_health", "FAIL", {"error": str(exc)})

    return False


async def login(client: httpx.AsyncClient):
    if not IDENTIFIER or not PASSWORD:
        record(
            "authentication",
            "NOT CONFIGURED",
            {"reason": "Set DEN_DEN_IDENTIFIER and DEN_DEN_PASSWORD"},
        )
        return None

    try:
        response = await client.post(
            f"{API_PREFIX}/auth/login",
            json={
                "identifier": IDENTIFIER,
                "password": PASSWORD,
            },
        )

        if response.status_code != 200:
            record(
                "authentication",
                "FAIL",
                {
                    "status_code": response.status_code,
                    "body": response.text[:300],
                },
            )
            return None

        body = response.json()
        tokens = body.get("tokens", {})
        access_token = tokens.get("access_token")

        if not access_token:
            record(
                "authentication",
                "FAIL",
                {"reason": "Response did not contain tokens.access_token"},
            )
            return None

        record("authentication", "PASS")
        return access_token

    except Exception as exc:
        record("authentication", "FAIL", {"error": str(exc)})
        return None


# ---------------------------------------------------------
# HTTP concurrency benchmark
# ---------------------------------------------------------

async def benchmark_http(client: httpx.AsyncClient):
    latencies = []
    failures = 0
    semaphore = asyncio.Semaphore(HTTP_CONCURRENCY)

    async def worker():
        nonlocal failures

        async with semaphore:
            started = time.perf_counter()

            try:
                response = await client.get("/health")
                elapsed = (time.perf_counter() - started) * 1000

                if response.status_code == 200:
                    latencies.append(elapsed)
                else:
                    failures += 1

            except Exception:
                failures += 1

    started_all = time.perf_counter()

    await asyncio.gather(
        *(worker() for _ in range(HTTP_REQUESTS))
    )

    total_seconds = time.perf_counter() - started_all

    summary = summarize_latencies(latencies)
    summary.update(
        {
            "requested": HTTP_REQUESTS,
            "failures": failures,
            "concurrency_limit": HTTP_CONCURRENCY,
            "duration_seconds": round(total_seconds, 3),
            "requests_per_second": round(
                len(latencies) / total_seconds, 2
            ) if total_seconds else 0,
        }
    )

    results["benchmarks"]["http_health"] = summary

    record(
        "http_concurrency_benchmark",
        "PASS" if failures == 0 and latencies else "FAIL",
        summary,
    )


# ---------------------------------------------------------
# WebSocket validation
# ---------------------------------------------------------

async def websocket_validation(access_token: str):
    if not CONVERSATION_ID:
        record(
            "websocket",
            "NOT CONFIGURED",
            {"reason": "Set DEN_DEN_CONVERSATION_ID"},
        )
        return

    ws_url = (
        BASE_URL.replace("https://", "wss://")
        .replace("http://", "ws://")
        + f"{API_PREFIX}/ws/conversations/{CONVERSATION_ID}"
    )

    try:
        async with websockets.connect(
            ws_url,
            open_timeout=10,
            close_timeout=5,
            ping_interval=20,
            ping_timeout=20,
        ) as websocket:

            await websocket.send(
                json.dumps(
                    {
                        "type": "authenticate",
                        "access_token": access_token,
                    }
                )
            )

            connected = False
            auth_deadline = time.monotonic() + 12

            while time.monotonic() < auth_deadline:
                raw = await asyncio.wait_for(
                    websocket.recv(),
                    timeout=5,
                )
                event = json.loads(raw)

                if event.get("type") == "connected":
                    connected = True
                    break

                if event.get("type") == "error":
                    raise RuntimeError(
                        f"WebSocket authentication error: {event}"
                    )

            if not connected:
                raise RuntimeError(
                    "Did not receive connected event after authentication"
                )

            record("websocket_authentication", "PASS")

            # Optional reconnect synchronization test.
            if LAST_RECEIVED_MESSAGE_ID:
                await websocket.send(
                    json.dumps(
                        {
                            "type": "authenticate",
                            "access_token": access_token,
                            "last_received_message_id":
                                LAST_RECEIVED_MESSAGE_ID,
                        }
                    )
                )

                # The normal protocol authenticates once on connection.
                # Recovery cursor should be included in the initial auth.
                # This branch is retained as an explicit note rather
                # than asserting a second authentication is supported.
                record(
                    "reconnect_sync",
                    "NOT TESTED",
                    {
                        "reason": (
                            "Cursor must be sent in initial authentication. "
                            "Use the dedicated reconnect test below."
                        )
                    },
                )

            if not ENABLE_WS_SEND:
                record(
                    "websocket_send_ack",
                    "NOT TESTED",
                    {
                        "reason": (
                            "Sending is disabled. Set DEN_DEN_WS_SEND=1 "
                            "to opt in; this creates a real message."
                        )
                    },
                )
                return

            client_message_id = str(uuid.uuid4())

            payload = {
                "type": "message",
                "client_message_id": client_message_id,
                "content": (
                    "Phase 13 validation message "
                    + datetime.now(timezone.utc).isoformat()
                ),
            }

            started = time.perf_counter()
            await websocket.send(json.dumps(payload))

            deadline = time.monotonic() + 15

            while time.monotonic() < deadline:
                raw = await asyncio.wait_for(
                    websocket.recv(),
                    timeout=10,
                )
                event = json.loads(raw)

                if event.get("type") == "error":
                    raise RuntimeError(f"WS error event: {event}")

                if event.get("type") == "message.ack":
                    data = event.get("data", event)

                    if data.get("client_message_id") == client_message_id:
                        elapsed_ms = (
                            time.perf_counter() - started
                        ) * 1000

                        record(
                            "websocket_send_ack",
                            "PASS",
                            {
                                "ack_latency_ms": round(elapsed_ms, 2),
                                "client_message_id": client_message_id,
                            },
                        )
                        return

            raise TimeoutError("Timed out waiting for matching message.ack")

    except Exception as exc:
        record("websocket", "FAIL", {"error": str(exc)})


# ---------------------------------------------------------
# Main
# ---------------------------------------------------------

async def main():
    print("\n=== DEN DEN CONNECT : PHASE 13 VALIDATION ===\n")

    timeout = httpx.Timeout(30)

    async with httpx.AsyncClient(
        base_url=BASE_URL,
        timeout=timeout,
    ) as client:

        healthy = await check_health(client)

        if healthy:
            await benchmark_http(client)

        token = await login(client)

        if token:
            await websocket_validation(token)

    results["finished_at"] = datetime.now(timezone.utc).isoformat()

    json_path = REPORT_DIR / "phase13_report.json"
    md_path = REPORT_DIR / "phase13_report.md"

    json_path.write_text(
        json.dumps(results, indent=2),
        encoding="utf-8",
    )

    lines = [
        "# DEN DEN CONNECT — Phase 13 Validation",
        "",
        f"- Started: {results['started_at']}",
        f"- Finished: {results['finished_at']}",
        f"- API: {BASE_URL}",
        "",
        "## Checks",
        "",
        "| Check | Status | Details |",
        "|---|---|---|",
    ]

    for name, item in results["checks"].items():
        details = json.dumps(item["details"]).replace("|", "\\|")
        lines.append(
            f"| {name} | {item['status']} | {details} |"
        )

    lines += ["", "## Benchmarks", ""]

    for name, item in results["benchmarks"].items():
        lines += [
            f"### {name}",
            "",
            "```json",
            json.dumps(item, indent=2),
            "```",
            "",
        ]

    lines += [
        "## Limitations",
        "",
        "- This run tests one configured API endpoint.",
        "- Cross-instance fanout is not proven by this script.",
        "- Failure injection/restart recovery is not performed.",
        "- Latency results apply only to the tested workload.",
        "- HTTP benchmark uses /health, not authenticated business APIs.",
        "",
    ]

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print("\nReports created:")
    print(f"  {json_path}")
    print(f"  {md_path}")
    print("\nValidation finished.")


if __name__ == "__main__":
    asyncio.run(main())
