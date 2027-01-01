"""Request counts and durations in Prometheus text format. Kept per process, reset on restart.

No tenant, user or record identifiers are used as labels.
"""

from collections import Counter

BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
_requests: Counter = Counter()  # (method, route, status)
_buckets: Counter = Counter()  # (route, upper bound)
_seconds: Counter = Counter()
_count: Counter = Counter()


def observe(method: str, route: str, status: int, seconds: float) -> None:
    _requests[(method, route, status)] += 1
    _seconds[route] += seconds
    _count[route] += 1
    for bound in BUCKETS:
        if seconds <= bound:
            _buckets[(route, bound)] += 1


def render(queues: dict[str, int]) -> str:
    lines = ["# TYPE auditmind_http_requests_total counter"]
    lines += [f'auditmind_http_requests_total{{method="{m}",route="{r}",status="{s}"}} {n}'
              for (m, r, s), n in sorted(_requests.items())]
    lines.append("# TYPE auditmind_http_request_seconds histogram")
    for route in sorted(_count):
        lines += [f'auditmind_http_request_seconds_bucket{{route="{route}",le="{b}"}} '
                  f"{_buckets[(route, b)]}" for b in BUCKETS]
        lines += [f'auditmind_http_request_seconds_bucket{{route="{route}",le="+Inf"}} '
                  f"{_count[route]}",
                  f'auditmind_http_request_seconds_sum{{route="{route}"}} {_seconds[route]:.6f}',
                  f'auditmind_http_request_seconds_count{{route="{route}"}} {_count[route]}']
    lines.append("# TYPE auditmind_queue_items gauge")
    lines += [f'auditmind_queue_items{{queue="{k}"}} {v}' for k, v in sorted(queues.items())]
    return "\n".join(lines) + "\n"
