"""
Tests for monitoring metrics collection and Prometheus export.

Tests cover:
- Metrics registration
- Value increment/observation
- Histogram buckets
- Prometheus export format
- Resource metrics collection
- Context managers for timing
"""

import pytest
import time
import sys
from pathlib import Path

from prometheus_client import REGISTRY
from orchestrator.monitoring import MetricsCollector, setup_prometheus_exporter


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch):
    """Keep legacy collector tests from mutating the app's default registry."""
    import orchestrator.monitoring.metrics_collector as mc
    import orchestrator.monitoring.prometheus_exporter as exporter

    original = list(REGISTRY._collector_to_names)
    for collector in original:
        REGISTRY.unregister(collector)
    monkeypatch.setenv("MONITORING_ENABLED", "false")
    monkeypatch.setattr(mc, "_metrics_collector", None)
    monkeypatch.setattr(exporter, "_exporter", None)
    yield
    for collector in list(REGISTRY._collector_to_names):
        REGISTRY.unregister(collector)
    for collector in original:
        REGISTRY.register(collector)


class TestMetricsCollector:
    """Test suite for MetricsCollector."""

    def setup_method(self):
        """Setup test fixtures."""
        # Clear Prometheus registry to avoid conflicts
        import orchestrator.monitoring.metrics_collector as mc
        mc._metrics_collector = None

        collectors = list(REGISTRY._collector_to_names.keys())
        for collector in collectors:
            try:
                REGISTRY.unregister(collector)
            except Exception:
                pass

        # Create fresh metrics collector
        self.metrics = MetricsCollector()

    def test_metrics_collector_initialization(self):
        """Test that MetricsCollector initializes all metrics."""
        # Verify metrics are registered
        metric_names = {
            name
            for family in REGISTRY.collect()
            for name in [family.name, *(sample.name for sample in family.samples)]
        }

        expected_metrics = [
            'api_requests',
            'api_request_duration_seconds',
            'api_errors',
            'active_connections',
            'stt_duration_seconds',
            'embedding_duration_seconds',
            'vector_search_duration_seconds',
            'tts_duration_seconds',
            'llm_fallback_duration_seconds',
            'intent_matches',
            'intent_confidence_score',
            'llm_fallback_rate',
            'llm_token_usage',
            'cpu_usage_percent',
            'memory_usage_bytes',
            'disk_usage_bytes'
        ]

        for metric in expected_metrics:
            # Check if metric name appears in any sample name (including suffixes like _total, _bucket)
            assert any(metric in sample_name for sample_name in metric_names), \
                f"Metric {metric} not found in registered metrics"

    def test_record_api_request(self):
        """Test recording API requests."""
        self.metrics.record_api_request("POST", "/voice/infer", 200, 0.5)

        # Check counter incremented
        for family in REGISTRY.collect():
            if family.name == 'api_requests':
                for sample in family.samples:
                    if (sample.labels.get('method') == 'POST' and
                        sample.labels.get('endpoint') == '/voice/infer' and
                        sample.labels.get('status') == '200'):
                        assert sample.value == 1.0
                        return

        pytest.fail("api_requests_total metric not found or not incremented")

    def test_record_api_error(self):
        """Test recording API errors."""
        self.metrics.record_api_error("/voice/infer", "ValueError")

        for family in REGISTRY.collect():
            if family.name == 'api_errors':
                for sample in family.samples:
                    if (sample.labels.get('endpoint') == '/voice/infer' and
                        sample.labels.get('error_type') == 'ValueError'):
                        assert sample.value == 1.0
                        return

        pytest.fail("api_errors_total metric not found or not incremented")

    def test_active_connections_gauge(self):
        """Test active connections gauge manipulation."""
        self.metrics.set_active_connections(5)

        for family in REGISTRY.collect():
            if family.name == 'active_connections':
                for sample in family.samples:
                    if sample.name == 'active_connections':
                        assert sample.value == 5.0
                        break
                break

        self.metrics.increment_active_connections()
        self.metrics.increment_active_connections()

        for family in REGISTRY.collect():
            if family.name == 'active_connections':
                for sample in family.samples:
                    if sample.name == 'active_connections':
                        assert sample.value == 7.0
                        break
                break

        self.metrics.decrement_active_connections()

        for family in REGISTRY.collect():
            if family.name == 'active_connections':
                for sample in family.samples:
                    if sample.name == 'active_connections':
                        assert sample.value == 6.0
                        return

        pytest.fail("active_connections gauge not working correctly")

    def test_record_pipeline_durations(self):
        """Test recording pipeline component durations."""
        self.metrics.record_stt_duration(0.5)
        self.metrics.record_embedding_duration(0.1)
        self.metrics.record_vector_search_duration(0.05)
        self.metrics.record_tts_duration(0.3)
        self.metrics.record_llm_fallback_duration(1.5)

        # Verify histograms recorded observations
        pipeline_metrics = [
            'stt_duration_seconds',
            'embedding_duration_seconds',
            'vector_search_duration_seconds',
            'tts_duration_seconds',
            'llm_fallback_duration_seconds'
        ]

        found_metrics = set()
        for family in REGISTRY.collect():
            if family.name in pipeline_metrics:
                # Check that histogram has samples
                for sample in family.samples:
                    if sample.name.endswith('_count'):
                        assert sample.value >= 1.0
                        found_metrics.add(family.name)
                        break

        assert len(found_metrics) == 5, f"Not all pipeline metrics recorded: {found_metrics}"

    def test_record_intent_match(self):
        """Test recording intent matches with confidence."""
        self.metrics.record_intent_match("intent_time_now", 0.85, "vector_search")

        # Check intent_matches_total
        for family in REGISTRY.collect():
            if family.name == 'intent_matches':
                for sample in family.samples:
                    if (sample.labels.get('intent_id') == 'intent_time_now' and
                        sample.labels.get('source') == 'vector_search'):
                        assert sample.value == 1.0
                        break

        # Check intent_confidence_score histogram
        for family in REGISTRY.collect():
            if family.name == 'intent_confidence_score':
                for sample in family.samples:
                    if sample.name == 'intent_confidence_score_count':
                        assert sample.value >= 1.0
                        break

    def test_llm_fallback_rate_calculation(self):
        """Test LLM fallback rate calculation."""
        # Record mix of vector search and LLM fallback matches
        for _ in range(8):
            self.metrics.record_intent_match("intent_test", 0.8, "vector_search")

        for _ in range(2):
            self.metrics.record_intent_match("intent_test", 0.5, "llm_fallback")

        # Check fallback rate
        for family in REGISTRY.collect():
            if family.name == 'llm_fallback_rate':
                for sample in family.samples:
                    if sample.name == 'llm_fallback_rate':
                        # 2 fallbacks out of 10 total = 0.2
                        assert abs(sample.value - 0.2) < 0.01
                        return

        pytest.fail("llm_fallback_rate not calculated correctly")

    def test_record_llm_tokens(self):
        """Test recording LLM token usage."""
        self.metrics.record_llm_tokens("gpt-4-turbo", 100, 50)

        prompt_tokens = 0
        completion_tokens = 0

        for family in REGISTRY.collect():
            if family.name == 'llm_token_usage':
                for sample in family.samples:
                    if (sample.name == 'llm_token_usage_total' and
                        sample.labels.get('model') == 'gpt-4-turbo' and
                        sample.labels.get('token_type') == 'prompt'):
                        prompt_tokens = sample.value
                    elif (sample.name == 'llm_token_usage_total' and
                          sample.labels.get('model') == 'gpt-4-turbo' and
                          sample.labels.get('token_type') == 'completion'):
                        completion_tokens = sample.value

        assert prompt_tokens == 100.0
        assert completion_tokens == 50.0

    def test_update_resource_metrics(self):
        """Test updating resource metrics (CPU, memory, disk)."""
        self.metrics.update_resource_metrics()

        # Check that resource metrics are set
        resource_metrics = {
            'cpu_usage_percent',
            'memory_usage_bytes',
            'disk_usage_bytes'
        }

        found_metrics = set()
        for family in REGISTRY.collect():
            if family.name in resource_metrics:
                for sample in family.samples:
                    if sample.name == family.name:
                        assert sample.value >= 0
                        found_metrics.add(family.name)

        assert len(found_metrics) == 3, f"Not all resource metrics updated: {found_metrics}"

    def test_request_timer_context_manager(self):
        """Test request timer context manager."""
        with self.metrics.time_request("POST", "/voice/infer") as timer:
            time.sleep(0.1)
            timer.set_status(200)

        # Verify request was recorded
        for family in REGISTRY.collect():
            if family.name == 'api_requests':
                for sample in family.samples:
                    if (sample.labels.get('method') == 'POST' and
                        sample.labels.get('endpoint') == '/voice/infer' and
                        sample.labels.get('status') == '200'):
                        assert sample.value == 1.0
                        break

        # Verify duration was recorded
        for family in REGISTRY.collect():
            if family.name == 'api_request_duration_seconds':
                for sample in family.samples:
                    if sample.name == 'api_request_duration_seconds_count':
                        assert sample.value >= 1.0
                        return

        pytest.fail("Request timer did not record metrics correctly")

    def test_request_timer_with_exception(self):
        """Test request timer records error when exception occurs."""
        try:
            with self.metrics.time_request("POST", "/voice/infer") as timer:
                raise ValueError("Test error")
        except ValueError:
            pass

        # Verify error was recorded
        for family in REGISTRY.collect():
            if family.name == 'api_errors':
                for sample in family.samples:
                    if (sample.labels.get('endpoint') == '/voice/infer' and
                        sample.labels.get('error_type') == 'ValueError'):
                        assert sample.value == 1.0
                        return

        pytest.fail("Request timer did not record error correctly")

    def test_pipeline_timer_context_manager(self):
        """Test pipeline timer context manager."""
        with self.metrics.time_pipeline("stt"):
            time.sleep(0.05)

        # Verify STT duration was recorded
        for family in REGISTRY.collect():
            if family.name == 'stt_duration_seconds':
                for sample in family.samples:
                    if sample.name == 'stt_duration_seconds_count':
                        assert sample.value >= 1.0
                        return

        pytest.fail("Pipeline timer did not record STT duration")

    def test_histogram_buckets(self):
        """Test that histograms use appropriate buckets."""
        # Record various durations
        self.metrics.record_api_request("GET", "/health", 200, 0.001)
        self.metrics.record_api_request("POST", "/voice/infer", 200, 0.5)
        self.metrics.record_api_request("POST", "/voice/infer", 200, 2.0)

        # Check buckets exist
        for family in REGISTRY.collect():
            if family.name == 'api_request_duration_seconds':
                bucket_samples = [s for s in family.samples if s.name.endswith('_bucket')]
                assert len(bucket_samples) > 0
                # Verify buckets cover expected ranges
                bucket_values = set(s.labels.get('le') for s in bucket_samples if s.labels.get('le'))
                assert '0.01' in bucket_values  # Low latency
                assert '0.5' in bucket_values   # Medium latency
                assert '2.5' in bucket_values   # High latency
                return

        pytest.fail("Histogram buckets not configured correctly")

    def test_multiple_requests_aggregation(self):
        """Test that multiple requests are aggregated correctly."""
        for i in range(10):
            self.metrics.record_api_request("POST", "/voice/infer", 200, 0.1 * i)

        # Check counter
        for family in REGISTRY.collect():
            if family.name == 'api_requests':
                for sample in family.samples:
                    if (sample.labels.get('method') == 'POST' and
                        sample.labels.get('endpoint') == '/voice/infer' and
                        sample.labels.get('status') == '200'):
                        assert sample.value == 10.0
                        break

        # Check histogram count
        for family in REGISTRY.collect():
            if family.name == 'api_request_duration_seconds':
                for sample in family.samples:
                    if (sample.name == 'api_request_duration_seconds_count' and
                        sample.labels.get('endpoint') == '/voice/infer'):
                        assert sample.value == 10.0
                        return

        pytest.fail("Multiple requests not aggregated correctly")

    def test_metric_labels(self):
        """Test that metric labels are correctly applied."""
        self.metrics.record_api_request("POST", "/voice/infer", 200, 0.5)
        self.metrics.record_api_request("GET", "/health", 200, 0.01)
        self.metrics.record_api_request("POST", "/voice/infer", 500, 1.0)

        # Collect all label combinations
        label_combinations = set()
        for family in REGISTRY.collect():
            if family.name == 'api_requests':
                for sample in family.samples:
                    labels = (
                        sample.labels.get('method'),
                        sample.labels.get('endpoint'),
                        sample.labels.get('status')
                    )
                    label_combinations.add(labels)

        assert ('POST', '/voice/infer', '200') in label_combinations
        assert ('GET', '/health', '200') in label_combinations
        assert ('POST', '/voice/infer', '500') in label_combinations
        assert len(label_combinations) >= 3


class TestPrometheusExporter:
    """Test suite for Prometheus exporter."""

    def test_exporter_initialization(self):
        """Test Prometheus exporter initialization."""
        exporter = setup_prometheus_exporter(port=8002, update_interval=10)
        assert exporter is not None
        assert exporter.port == 8002
        assert exporter.update_interval == 10

    def test_get_metrics_output(self):
        """Test that metrics can be exported in Prometheus format."""
        exporter = setup_prometheus_exporter(port=8003)
        metrics_output = exporter.get_metrics()

        assert metrics_output is not None
        assert isinstance(metrics_output, bytes)
        # Check for Prometheus format indicators
        assert b'HELP' in metrics_output or b'TYPE' in metrics_output


class TestMetricsIntegration:
    """Integration tests for monitoring system."""

    def test_end_to_end_request_tracking(self):
        """Test end-to-end request tracking with all metrics."""
        metrics = MetricsCollector()

        # Simulate complete request pipeline
        with metrics.time_request("POST", "/voice/infer") as timer:
            # STT
            with metrics.time_pipeline("stt"):
                time.sleep(0.01)

            # Embedding
            with metrics.time_pipeline("embedding"):
                time.sleep(0.01)

            # Vector search
            with metrics.time_pipeline("vector_search"):
                time.sleep(0.01)

            # Intent match
            metrics.record_intent_match("intent_time_now", 0.85, "vector_search")

            # TTS
            with metrics.time_pipeline("tts"):
                time.sleep(0.01)

            timer.set_status(200)

        # Verify all metrics were recorded
        metric_families = {family.name for family in REGISTRY.collect()}

        assert 'api_requests' in metric_families
        assert 'stt_duration_seconds' in metric_families
        assert 'embedding_duration_seconds' in metric_families
        assert 'vector_search_duration_seconds' in metric_families
        assert 'intent_matches' in metric_families
        assert 'tts_duration_seconds' in metric_families
