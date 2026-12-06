"""Prometheus metrics shared by every service.

Three metric types:
- Counter:   only goes up (requests served). Prometheus computes rates from it: rate(x[1m]).
- Gauge:     goes up and down (connections in use right now).
- Histogram: counts observations in buckets (request took 0.1s / 0.5s / 2s ...),
             which lets Prometheus estimate percentiles like p95 latency.

These follow the RED method (Rate, Errors, Duration), the standard set of signals for
request-driven services, plus saturation signals (DB pool, cache, memory).

Labels must have LOW cardinality: use the route template "/orders/{order_id}", never the
real path "/orders/123", or every order id becomes a new time series.
"""

from prometheus_client import Counter, Gauge, Histogram

LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)

HTTP_REQUESTS = Counter(
    "http_requests_total",
    "HTTP requests handled, by status code",
    ["service", "method", "route", "status"],
)

HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "Time to handle an HTTP request",
    ["service", "method", "route"],
    buckets=LATENCY_BUCKETS,
)

DEPENDENCY_LATENCY = Histogram(
    "dependency_request_duration_seconds",
    "Time spent calling another service; outcome = ok | error | timeout | unreachable",
    ["service", "dependency", "outcome"],
    buckets=LATENCY_BUCKETS,
)

DB_POOL_MAX = Gauge("db_pool_connections_max", "Configured DB pool size", ["service"])
DB_POOL_IN_USE = Gauge("db_pool_connections_in_use", "DB connections currently checked out", ["service"])

DB_QUERY_LATENCY = Histogram(
    "db_query_duration_seconds",
    "Time spent running a named SQL query",
    ["service", "query"],
    buckets=LATENCY_BUCKETS,
)

CACHE_REQUESTS = Counter(
    "cache_requests_total",
    "Cache lookups; result = hit | miss | error",
    ["service", "result"],
)

APP_INFO = Gauge(
    "app_info",
    "Always 1; labels tell which version of the service is running",
    ["service", "version"],
)
