"""
Metrics Collector for IntentFlow.

Collects and exposes metrics for:
- System health (API requests, errors, connections)
- Pipeline performance (STT, embedding, vector search, TTS, LLM)
- Business metrics (intent matches, confidence, fallback rate)
- Resource utilization (CPU, memory, disk)
"""

import time
import psutil
from typing import Optional, Dict, Any
from prometheus_client import Counter, Histogram, Gauge, Info


class MetricsCollector:
    """
    Centralized metrics collector using Prometheus client library.

    Metrics are exposed via prometheus_client and can be scraped by Prometheus.
    """

    def __init__(self):
        """Initialize all Prometheus metrics."""

        # System Health Metrics
        self.api_requests_total = Counter(
            'api_requests_total',
            'Total number of API requests',
            ['method', 'endpoint', 'status']
        )

        self.api_request_duration = Histogram(
            'api_request_duration_seconds',
            'API request latency in seconds',
            ['endpoint'],
            buckets=(0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1.0, 2.5, 5.0, 7.5, 10.0)
        )

        self.api_errors_total = Counter(
            'api_errors_total',
            'Total number of API errors',
            ['endpoint', 'error_type']
        )

        self.active_connections = Gauge(
            'active_connections',
            'Number of active connections'
        )

        # Pipeline Performance Metrics
        self.stt_duration = Histogram(
            'stt_duration_seconds',
            'STT processing duration in seconds',
            buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0)
        )

        self.embedding_duration = Histogram(
            'embedding_duration_seconds',
            'Embedding generation duration in seconds',
            buckets=(0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3, 0.5, 1.0)
        )

        self.vector_search_duration = Histogram(
            'vector_search_duration_seconds',
            'Vector search duration in seconds',
            buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2, 0.5)
        )

        self.tts_duration = Histogram(
            'tts_duration_seconds',
            'TTS synthesis duration in seconds',
            buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0)
        )

        self.llm_fallback_duration = Histogram(
            'llm_fallback_duration_seconds',
            'LLM fallback duration in seconds',
            buckets=(0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 7.5, 10.0)
        )

        # Business Metrics
        self.intent_matches_total = Counter(
            'intent_matches_total',
            'Total number of intent matches',
            ['intent_id', 'source']
        )

        self.intent_confidence_score = Histogram(
            'intent_confidence_score',
            'Intent matching confidence scores',
            buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0)
        )

        self.llm_fallback_rate = Gauge(
            'llm_fallback_rate',
            'Current LLM fallback rate (rolling window)'
        )

        self.llm_token_usage_total = Counter(
            'llm_token_usage_total',
            'Total LLM tokens used',
            ['model', 'token_type']
        )

        # Resource Metrics
        self.cpu_usage_percent = Gauge(
            'cpu_usage_percent',
            'CPU usage percentage'
        )

        self.memory_usage_bytes = Gauge(
            'memory_usage_bytes',
            'Memory usage in bytes'
        )

        self.disk_usage_bytes = Gauge(
            'disk_usage_bytes',
            'Disk usage in bytes'
        )

        # System Info
        self.system_info = Info(
            'system_info',
            'System information'
        )

        # Initialize system info
        self._update_system_info()

        # Fallback tracking for rate calculation
        self._total_requests = 0
        self._fallback_requests = 0

    def _update_system_info(self):
        """Update system information metric."""
        import platform
        import sys

        self.system_info.info({
            'python_version': sys.version.split()[0],
            'platform': platform.system(),
            'platform_release': platform.release(),
            'architecture': platform.machine()
        })

    # System Health Methods

    def record_api_request(self, method: str, endpoint: str, status: int, duration: float):
        """
        Record an API request with method, endpoint, status, and duration.

        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path
            status: HTTP status code
            duration: Request duration in seconds
        """
        self.api_requests_total.labels(method=method, endpoint=endpoint, status=str(status)).inc()
        self.api_request_duration.labels(endpoint=endpoint).observe(duration)

    def record_api_error(self, endpoint: str, error_type: str):
        """
        Record an API error.

        Args:
            endpoint: API endpoint where error occurred
            error_type: Type of error (validation, system, etc.)
        """
        self.api_errors_total.labels(endpoint=endpoint, error_type=error_type).inc()

    def set_active_connections(self, count: int):
        """
        Set the current number of active connections.

        Args:
            count: Number of active connections
        """
        self.active_connections.set(count)

    def increment_active_connections(self):
        """Increment active connections by 1."""
        self.active_connections.inc()

    def decrement_active_connections(self):
        """Decrement active connections by 1."""
        self.active_connections.dec()

    # Pipeline Performance Methods

    def record_stt_duration(self, duration: float):
        """Record STT processing duration in seconds."""
        self.stt_duration.observe(duration)

    def record_embedding_duration(self, duration: float):
        """Record embedding generation duration in seconds."""
        self.embedding_duration.observe(duration)

    def record_vector_search_duration(self, duration: float):
        """Record vector search duration in seconds."""
        self.vector_search_duration.observe(duration)

    def record_tts_duration(self, duration: float):
        """Record TTS synthesis duration in seconds."""
        self.tts_duration.observe(duration)

    def record_llm_fallback_duration(self, duration: float):
        """Record LLM fallback duration in seconds."""
        self.llm_fallback_duration.observe(duration)

    # Business Metrics Methods

    def record_intent_match(self, intent_id: str, confidence: float, source: str = "vector_search"):
        """
        Record an intent match with confidence score.

        Args:
            intent_id: Matched intent ID
            confidence: Confidence score (0.0 - 1.0)
            source: Match source (vector_search, llm_fallback)
        """
        self.intent_matches_total.labels(intent_id=intent_id, source=source).inc()
        self.intent_confidence_score.observe(confidence)

        # Update fallback rate
        self._total_requests += 1
        if source == "llm_fallback":
            self._fallback_requests += 1

        # Calculate rolling fallback rate (last 100 requests)
        if self._total_requests > 100:
            self._total_requests = 100
            self._fallback_requests = min(self._fallback_requests, 100)

        if self._total_requests > 0:
            rate = self._fallback_requests / self._total_requests
            self.llm_fallback_rate.set(rate)

    def record_llm_tokens(self, model: str, prompt_tokens: int, completion_tokens: int):
        """
        Record LLM token usage.

        Args:
            model: LLM model name
            prompt_tokens: Number of prompt tokens
            completion_tokens: Number of completion tokens
        """
        self.llm_token_usage_total.labels(model=model, token_type='prompt').inc(prompt_tokens)
        self.llm_token_usage_total.labels(model=model, token_type='completion').inc(completion_tokens)

    # Resource Metrics Methods

    def update_resource_metrics(self):
        """Update CPU, memory, and disk usage metrics."""
        # CPU usage
        cpu_percent = psutil.cpu_percent(interval=0.1)
        self.cpu_usage_percent.set(cpu_percent)

        # Memory usage
        memory = psutil.virtual_memory()
        self.memory_usage_bytes.set(memory.used)

        # Disk usage
        disk = psutil.disk_usage('/')
        self.disk_usage_bytes.set(disk.used)

    # Context Manager for Request Timing

    class RequestTimer:
        """Context manager for timing API requests."""

        def __init__(self, collector: 'MetricsCollector', method: str, endpoint: str):
            self.collector = collector
            self.method = method
            self.endpoint = endpoint
            self.start_time = None
            self.status = None

        def __enter__(self):
            self.start_time = time.time()
            self.collector.increment_active_connections()
            return self

        def set_status(self, status: int):
            """Set the HTTP status code."""
            self.status = status

        def __exit__(self, exc_type, exc_val, exc_tb):
            duration = time.time() - self.start_time
            status = self.status or (500 if exc_type else 200)

            self.collector.record_api_request(
                self.method,
                self.endpoint,
                status,
                duration
            )

            if exc_type:
                error_type = exc_type.__name__ if exc_type else "unknown"
                self.collector.record_api_error(self.endpoint, error_type)

            self.collector.decrement_active_connections()

    def time_request(self, method: str, endpoint: str) -> RequestTimer:
        """
        Create a context manager for timing API requests.

        Usage:
            with metrics.time_request("POST", "/voice/infer") as timer:
                response = process_request()
                timer.set_status(200)

        Args:
            method: HTTP method
            endpoint: API endpoint

        Returns:
            RequestTimer context manager
        """
        return self.RequestTimer(self, method, endpoint)

    class PipelineTimer:
        """Context manager for timing pipeline components."""

        def __init__(self, collector: 'MetricsCollector', component: str):
            self.collector = collector
            self.component = component
            self.start_time = None

        def __enter__(self):
            self.start_time = time.time()
            return self

        def __exit__(self, exc_type, exc_val, exc_tb):
            duration = time.time() - self.start_time

            if self.component == "stt":
                self.collector.record_stt_duration(duration)
            elif self.component == "embedding":
                self.collector.record_embedding_duration(duration)
            elif self.component == "vector_search":
                self.collector.record_vector_search_duration(duration)
            elif self.component == "tts":
                self.collector.record_tts_duration(duration)
            elif self.component == "llm_fallback":
                self.collector.record_llm_fallback_duration(duration)

    def time_pipeline(self, component: str) -> PipelineTimer:
        """
        Create a context manager for timing pipeline components.

        Usage:
            with metrics.time_pipeline("stt"):
                text = stt_service.transcribe(audio)

        Args:
            component: Component name (stt, embedding, vector_search, tts, llm_fallback)

        Returns:
            PipelineTimer context manager
        """
        return self.PipelineTimer(self, component)


# Global singleton instance
_metrics_collector: Optional[MetricsCollector] = None


def get_metrics_collector() -> MetricsCollector:
    """
    Get the global metrics collector instance.

    Returns:
        MetricsCollector singleton instance
    """
    global _metrics_collector
    if _metrics_collector is None:
        _metrics_collector = MetricsCollector()
    return _metrics_collector
