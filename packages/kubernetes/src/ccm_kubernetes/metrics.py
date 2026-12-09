"""One registry per app/process. Prometheus attaches service/Pod target labels."""

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, ProcessCollector


class Metrics:
    def __init__(self) -> None:
        # A dedicated registry also lets tests create multiple app instances.
        self.registry = CollectorRegistry()
        ProcessCollector(registry=self.registry)  # /proc process metrics in Linux containers.
        self.requests = Counter(
            "ccm_http_requests_total", "Business HTTP responses by route and status.",
            ["method", "route", "status"], registry=self.registry,
        )
        self.duration = Histogram(
            "ccm_http_request_duration_seconds", "Server handling time to response headers.",
            ["method", "route"],
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20),
            registry=self.registry,
        )
        self.in_progress = Gauge(
            "ccm_http_requests_in_progress", "Business HTTP requests currently being handled.",
            registry=self.registry,
        )
