# DEN DEN CONNECT — Phase 13 Validation

- Started: 2026-12-06T07:21:36.118694+00:00
- Finished: 2026-12-06T07:21:37.390030+00:00
- API: http://localhost:8000

## Checks

| Check | Status | Details |
|---|---|---|
| api_health | PASS | {"status_code": 200, "latency_ms": 31.2} |
| http_concurrency_benchmark | PASS | {"count": 100, "p50_ms": 133.17, "p95_ms": 353.09, "p99_ms": 485.89, "min_ms": 39.85, "max_ms": 505.78, "mean_ms": 149.63, "requested": 100, "failures": 0, "concurrency_limit": 20, "duration_seconds": 0.84, "requests_per_second": 119.03} |
| authentication | PASS | {} |
| websocket_authentication | PASS | {} |
| websocket_send_ack | PASS | {"ack_latency_ms": 24.95, "client_message_id": "678f9c02-ce4e-4c6d-ad91-69ddfc6f2d11"} |

## Benchmarks

### http_health

```json
{
  "count": 100,
  "p50_ms": 133.17,
  "p95_ms": 353.09,
  "p99_ms": 485.89,
  "min_ms": 39.85,
  "max_ms": 505.78,
  "mean_ms": 149.63,
  "requested": 100,
  "failures": 0,
  "concurrency_limit": 20,
  "duration_seconds": 0.84,
  "requests_per_second": 119.03
}
```

## Limitations

- This run tests one configured API endpoint.
- Cross-instance fanout is not proven by this script.
- Failure injection/restart recovery is not performed.
- Latency results apply only to the tested workload.
- HTTP benchmark uses /health, not authenticated business APIs.
