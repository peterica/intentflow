# IntentFlow Metrics Guide

## Overview

IntentFlow uses Prometheus for metrics collection and Grafana for visualization. This guide describes all available metrics, their meanings, and how to use them for monitoring and troubleshooting.

## Metrics Categories

### System Health Metrics

#### `api_requests_total`
- **Type**: Counter
- **Labels**: `method`, `endpoint`, `status`
- **Description**: Total number of API requests received
- **Usage**: Track request volume and distribution across endpoints

```promql
# Request rate by endpoint
rate(api_requests_total[5m])

# Total requests in last hour
sum(increase(api_requests_total[1h]))
```

#### `api_request_duration_seconds`
- **Type**: Histogram
- **Labels**: `endpoint`
- **Buckets**: 0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1.0, 2.5, 5.0, 7.5, 10.0 (seconds)
- **Description**: API request latency in seconds
- **Usage**: Monitor API performance and latency percentiles

```promql
# P95 latency
histogram_quantile(0.95, rate(api_request_duration_seconds_bucket[5m]))

# P99 latency by endpoint
histogram_quantile(0.99, rate(api_request_duration_seconds_bucket[5m])) by (endpoint)
```

#### `api_errors_total`
- **Type**: Counter
- **Labels**: `endpoint`, `error_type`
- **Description**: Total number of API errors
- **Usage**: Track error rates and types

```promql
# Error rate
rate(api_errors_total[5m])

# Errors by type
sum by (error_type) (increase(api_errors_total[1h]))
```

#### `active_connections`
- **Type**: Gauge
- **Description**: Number of currently active connections
- **Usage**: Monitor connection pool utilization

```promql
# Current active connections
active_connections

# Max connections in last hour
max_over_time(active_connections[1h])
```

### Pipeline Performance Metrics

#### `stt_duration_seconds`
- **Type**: Histogram
- **Buckets**: 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0 (seconds)
- **Description**: Speech-to-text processing duration
- **Target**: P95 < 1.0s

```promql
# P95 STT latency
histogram_quantile(0.95, rate(stt_duration_seconds_bucket[5m]))
```

#### `embedding_duration_seconds`
- **Type**: Histogram
- **Buckets**: 0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2, 0.3, 0.5, 1.0 (seconds)
- **Description**: Embedding generation duration
- **Target**: P95 < 0.2s

```promql
# P95 embedding latency
histogram_quantile(0.95, rate(embedding_duration_seconds_bucket[5m]))
```

#### `vector_search_duration_seconds`
- **Type**: Histogram
- **Buckets**: 0.001, 0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2, 0.5 (seconds)
- **Description**: Vector search duration
- **Target**: P95 < 0.1s

```promql
# P95 vector search latency
histogram_quantile(0.95, rate(vector_search_duration_seconds_bucket[5m]))
```

#### `tts_duration_seconds`
- **Type**: Histogram
- **Buckets**: 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0 (seconds)
- **Description**: Text-to-speech synthesis duration
- **Target**: P95 < 1.0s

```promql
# P95 TTS latency
histogram_quantile(0.95, rate(tts_duration_seconds_bucket[5m]))
```

#### `llm_fallback_duration_seconds`
- **Type**: Histogram
- **Buckets**: 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 7.5, 10.0 (seconds)
- **Description**: LLM fallback processing duration
- **Target**: P95 < 5.0s

```promql
# P95 LLM fallback latency
histogram_quantile(0.95, rate(llm_fallback_duration_seconds_bucket[5m]))
```

### Business Metrics

#### `intent_matches_total`
- **Type**: Counter
- **Labels**: `intent_id`, `source` (vector_search | llm_fallback)
- **Description**: Total number of intent matches
- **Usage**: Track intent usage and match sources

```promql
# Top 10 intents
topk(10, sum by (intent_id) (rate(intent_matches_total[1h])))

# Fallback matches rate
rate(intent_matches_total{source="llm_fallback"}[5m])
```

#### `intent_confidence_score`
- **Type**: Histogram
- **Buckets**: 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0
- **Description**: Intent matching confidence scores
- **Target**: Median > 0.75

```promql
# Median confidence
histogram_quantile(0.50, rate(intent_confidence_score_bucket[10m]))

# P25 confidence (lower quartile)
histogram_quantile(0.25, rate(intent_confidence_score_bucket[10m]))
```

#### `llm_fallback_rate`
- **Type**: Gauge
- **Description**: Current LLM fallback rate (rolling window of last 100 requests)
- **Target**: < 0.30 (30%)

```promql
# Current fallback rate
llm_fallback_rate

# Average fallback rate over 1 hour
avg_over_time(llm_fallback_rate[1h])
```

#### `llm_token_usage_total`
- **Type**: Counter
- **Labels**: `model`, `token_type` (prompt | completion)
- **Description**: Total LLM tokens used
- **Usage**: Track LLM API costs

```promql
# Token usage by model
sum by (model) (rate(llm_token_usage_total[1h]))

# Daily token consumption
sum(increase(llm_token_usage_total[24h]))
```

### Resource Metrics

#### `cpu_usage_percent`
- **Type**: Gauge
- **Description**: CPU usage percentage
- **Target**: < 80%

```promql
# Current CPU usage
cpu_usage_percent

# Max CPU usage in last hour
max_over_time(cpu_usage_percent[1h])
```

#### `memory_usage_bytes`
- **Type**: Gauge
- **Description**: Memory usage in bytes
- **Target**: < 6GB (adjustable)

```promql
# Memory usage in GB
memory_usage_bytes / (1024 * 1024 * 1024)

# Max memory usage in last hour
max_over_time(memory_usage_bytes[1h]) / (1024 * 1024 * 1024)
```

#### `disk_usage_bytes`
- **Type**: Gauge
- **Description**: Disk usage in bytes
- **Target**: < 80% of available space

```promql
# Disk usage in GB
disk_usage_bytes / (1024 * 1024 * 1024)
```

## Usage Examples

### Monitoring Pipeline Health

```promql
# Total pipeline latency (sum of components)
histogram_quantile(0.95, rate(stt_duration_seconds_bucket[5m])) +
histogram_quantile(0.95, rate(embedding_duration_seconds_bucket[5m])) +
histogram_quantile(0.95, rate(vector_search_duration_seconds_bucket[5m])) +
histogram_quantile(0.95, rate(tts_duration_seconds_bucket[5m]))
```

### Identifying Performance Bottlenecks

```promql
# Component with highest P95 latency
max by (component) (
  histogram_quantile(0.95, rate(stt_duration_seconds_bucket[5m])),
  histogram_quantile(0.95, rate(embedding_duration_seconds_bucket[5m])),
  histogram_quantile(0.95, rate(vector_search_duration_seconds_bucket[5m])),
  histogram_quantile(0.95, rate(tts_duration_seconds_bucket[5m]))
)
```

### Calculating Intent Match Success Rate

```promql
# Percentage of requests matched by vector search (not fallback)
sum(rate(intent_matches_total{source="vector_search"}[1h])) /
sum(rate(intent_matches_total[1h])) * 100
```

### Cost Estimation for LLM Usage

```promql
# Approximate daily LLM cost (assuming $0.01 per 1K tokens)
(sum(increase(llm_token_usage_total{token_type="prompt"}[24h])) * 0.00001) +
(sum(increase(llm_token_usage_total{token_type="completion"}[24h])) * 0.00001)
```

## Code Integration

### Recording Metrics in Application Code

```python
from orchestrator.monitoring import get_metrics_collector

metrics = get_metrics_collector()

# Using context managers for automatic timing
with metrics.time_request("POST", "/voice/infer") as timer:
    # STT
    with metrics.time_pipeline("stt"):
        text = stt_service.transcribe(audio)

    # Embedding
    with metrics.time_pipeline("embedding"):
        vector = embedding_service.encode(text)

    # Vector search
    with metrics.time_pipeline("vector_search"):
        candidates = vector_search.search(vector, topk=5)

    # Intent matching
    if candidates[0].score >= threshold:
        metrics.record_intent_match(
            intent_id=candidates[0].intent_id,
            confidence=candidates[0].score,
            source="vector_search"
        )
    else:
        # LLM fallback
        with metrics.time_pipeline("llm_fallback"):
            response = llm_service.generate(text)

        metrics.record_intent_match(
            intent_id="fallback",
            confidence=0.0,
            source="llm_fallback"
        )

    # TTS
    with metrics.time_pipeline("tts"):
        audio_response = tts_service.synthesize(response_text)

    timer.set_status(200)
```

### Tracking LLM Token Usage

```python
# After LLM API call
response = llm_client.create_completion(...)

metrics.record_llm_tokens(
    model="gpt-4-turbo",
    prompt_tokens=response.usage.prompt_tokens,
    completion_tokens=response.usage.completion_tokens
)
```

## Alert Threshold Recommendations

| Metric | Warning | Critical |
|--------|---------|----------|
| Error Rate | > 5% | > 10% |
| P95 API Latency | > 2.0s | > 5.0s |
| LLM Fallback Rate | > 35% | > 50% |
| CPU Usage | > 80% | > 95% |
| Memory Usage | > 6GB | > 7.5GB |
| Intent Confidence (P50) | < 0.60 | < 0.50 |

## Troubleshooting

### High Error Rate
1. Check `api_errors_total` by `error_type` to identify failure patterns
2. Examine application logs for stack traces
3. Verify external dependencies (Weaviate, OpenAI API) are healthy

### High Latency
1. Use pipeline component histograms to identify bottleneck
2. Check resource metrics (CPU, memory) for saturation
3. Review recent code changes or configuration updates

### High Fallback Rate
1. Check `intent_confidence_score` distribution
2. Review vector search parameters (INTENT_THRESH, TOPK)
3. Analyze failing queries to identify missing intents
4. Consider intent library expansion or refinement

### Resource Exhaustion
1. Monitor trends in resource metrics over time
2. Check for memory leaks (steadily increasing memory_usage_bytes)
3. Review process count and connection pooling
4. Consider horizontal scaling or resource limit increases

## Grafana Dashboard Setup

IntentFlow includes pre-built Grafana dashboards:

1. **System Overview** (`system_overview.json`)
   - Request rate and error rate
   - API latency percentiles
   - Active connections
   - Resource utilization (CPU, memory, disk)

2. **Pipeline Performance** (`pipeline_performance.json`)
   - Component-wise latency breakdown
   - Pipeline duration stacking
   - Performance trends over time

3. **Intent Analytics** (`intent_analytics.json`)
   - Top intents by volume
   - Intent confidence distribution
   - LLM fallback rate trends
   - Token usage and cost estimates

To import dashboards:
1. Access Grafana at `http://localhost:3000`
2. Login (default: admin/admin)
3. Navigate to Dashboards → Import
4. Upload JSON files from `monitoring/grafana/dashboards/`

## Prometheus Query Tips

### Aggregation Operators
- `sum()`: Total across all series
- `avg()`: Average value
- `min()` / `max()`: Minimum/maximum value
- `count()`: Number of series
- `topk(N, ...)`: Top N series by value
- `bottomk(N, ...)`: Bottom N series by value

### Range Functions
- `rate()`: Per-second rate over time range
- `increase()`: Total increase over time range
- `avg_over_time()`: Average value over time range
- `max_over_time()`: Maximum value in time range
- `min_over_time()`: Minimum value in time range

### Label Matching
```promql
# Exact match
api_requests_total{endpoint="/voice/infer"}

# Regex match
api_requests_total{endpoint=~"/voice/.*"}

# Negative match
api_requests_total{endpoint!="/health"}

# Multiple labels
api_requests_total{method="POST", status="200"}
```

## Best Practices

1. **Use Recording Rules**: Pre-calculate expensive queries for dashboards
2. **Limit Cardinality**: Avoid high-cardinality labels (user_id, session_id)
3. **Set Retention**: Configure appropriate data retention (default: 30 days)
4. **Dashboard Organization**: Group related panels and use templating
5. **Alert Tuning**: Start conservative, adjust based on false positive rate
6. **Documentation**: Keep metric descriptions up-to-date as system evolves

## Further Reading

- [Prometheus Documentation](https://prometheus.io/docs/)
- [Grafana Documentation](https://grafana.com/docs/)
- [Prometheus Best Practices](https://prometheus.io/docs/practices/)
- [PromQL Tutorial](https://prometheus.io/docs/prometheus/latest/querying/basics/)
