"""
Prometheus exporter for IntentFlow metrics.

Exposes metrics endpoint for Prometheus scraping.
"""

import os
import logging
from typing import Optional
from prometheus_client import start_http_server, REGISTRY, generate_latest
from prometheus_client.core import CollectorRegistry
import threading

from .metrics_collector import get_metrics_collector

logger = logging.getLogger(__name__)


class PrometheusExporter:
    """
    Prometheus exporter that exposes metrics via HTTP endpoint.

    Metrics are exposed at /metrics endpoint and can be scraped by Prometheus.
    """

    def __init__(self, port: int = 8001, update_interval: int = 15):
        """
        Initialize Prometheus exporter.

        Args:
            port: Port to expose metrics endpoint (default: 8001)
            update_interval: Resource metrics update interval in seconds (default: 15)
        """
        self.port = port
        self.update_interval = update_interval
        self.metrics_collector = get_metrics_collector()
        self._server_thread: Optional[threading.Thread] = None
        self._update_thread: Optional[threading.Thread] = None
        self._running = False

    def start(self):
        """
        Start the Prometheus HTTP server and resource metrics updater.

        The metrics endpoint will be available at http://localhost:{port}/metrics
        """
        if self._running:
            logger.warning("Prometheus exporter is already running")
            return

        try:
            # Start Prometheus HTTP server
            start_http_server(self.port)
            self._running = True
            logger.info(f"Prometheus metrics endpoint started on port {self.port}")

            # Start resource metrics updater in background thread
            self._update_thread = threading.Thread(
                target=self._update_resource_metrics_loop,
                daemon=True
            )
            self._update_thread.start()
            logger.info(f"Resource metrics updater started (interval: {self.update_interval}s)")

        except OSError as e:
            logger.error(f"Failed to start Prometheus exporter: {e}")
            raise

    def _update_resource_metrics_loop(self):
        """Background loop to periodically update resource metrics."""
        import time

        while self._running:
            try:
                self.metrics_collector.update_resource_metrics()
            except Exception as e:
                logger.error(f"Error updating resource metrics: {e}")

            time.sleep(self.update_interval)

    def stop(self):
        """Stop the Prometheus exporter."""
        self._running = False
        logger.info("Prometheus exporter stopped")

    def get_metrics(self) -> bytes:
        """
        Get current metrics in Prometheus text format.

        Returns:
            Metrics in Prometheus exposition format
        """
        return generate_latest(REGISTRY)


# Global singleton instance
_exporter: Optional[PrometheusExporter] = None


def setup_prometheus_exporter(port: Optional[int] = None, update_interval: int = 15) -> PrometheusExporter:
    """
    Setup and start Prometheus exporter.

    Args:
        port: Port to expose metrics (default: from env METRICS_EXPORT_PORT or 8001)
        update_interval: Resource metrics update interval in seconds (default: 15)

    Returns:
        PrometheusExporter instance
    """
    global _exporter

    if _exporter is not None:
        logger.warning("Prometheus exporter already initialized")
        return _exporter

    # Get port from environment or use default
    if port is None:
        port = int(os.getenv('METRICS_EXPORT_PORT', '8001'))

    _exporter = PrometheusExporter(port=port, update_interval=update_interval)

    # Only start if monitoring is enabled
    monitoring_enabled = os.getenv('MONITORING_ENABLED', 'true').lower() == 'true'
    if monitoring_enabled:
        _exporter.start()
    else:
        logger.info("Monitoring is disabled (MONITORING_ENABLED=false)")

    return _exporter


def get_prometheus_exporter() -> Optional[PrometheusExporter]:
    """
    Get the global Prometheus exporter instance.

    Returns:
        PrometheusExporter instance or None if not initialized
    """
    return _exporter
