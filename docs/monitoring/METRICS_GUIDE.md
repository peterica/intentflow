# IntentFlow Metrics Guide

What `GET /metrics` of the API exports, and the dashboards and alert rules built on it.
`orchestrator/tests/test_monitoring_metrics.py` compares the inventory, the dashboards and the
rules with the real app, so a query of a metric that does not exist fails in CI.

## Exported

Prometheus scrapes `host.docker.internal:8000/metrics` every 15 seconds.

### Application (`orchestrator/monitoring/edge_metrics.py`)

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `edge_query_requests_total` | counter | `risk_grade`, `source`, `degraded` | Edge queries. Every error has `risk_grade="none"`, `source="error"` |
| `edge_query_errors_total` | counter | `code` | The same errors by contract code: `INVALID_REQUEST`, `UNAUTHORIZED`, `RATE_LIMITED`, `INTERNAL`, `UNAVAILABLE`, `DEADLINE_EXCEEDED`. `RATE_LIMITED` is never returned today and stays 0 |
| `edge_query_duration_seconds` | histogram | - | From receiving a query to its response. 400 and 401 are not observed |
| `edge_stage_duration_seconds` | histogram | `stage` | `guard`, `embed`, `search`, `llm`, `decide`, `validate` |
| `edge_guardrail_blocked_total` | counter | `reason` | `blocked_pattern`, `prompt_injection`, `blocked_hint`, `unsupported_command`, `unknown_tool`, or `other`. Both endpoints |
| `edge_degraded_total` | counter | - | Answers with `degraded: true` |
| `edge_llm_busy_total` | counter | - | Queries that skipped the LLM because `EDGE_LLM_MAX_IN_FLIGHT` calls were already running or waiting. They are answered with the fallback, so they also count as degraded |
| `edge_llm_circuit_open` | gauge | - | Ollama circuit state: 0 closed, 1 open |
| `edge_llm_unreachable_total` | counter | `reason` | Connection refused, connection timeout, or HTTP 5xx; fixed labels `connect_refused`, `connect_timeout`, `http_5xx` |
| `edge_llm_circuit_skipped_total` | counter | - | Requests skipped while the circuit is open or a half-open trial runs |
| `tool_executions_total` | counter | `tool`, `outcome` | Requests to `/v1/tools/execute`. `outcome`: `applied`, `replayed`, `read`, `rejected`, `blocked`. An unregistered tool is `unknown` |

Buckets in seconds:

- `edge_query_duration_seconds`: 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5
- `edge_stage_duration_seconds`: 0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.15, 0.2, 0.4, 0.8, 1.2, 2.0, 5.0

Things to know when writing a query:

- For a server error ratio use `edge_query_errors_total` and `edge_query_duration_seconds_count`,
  not `source="error"`, which also counts 400 and 401.
- An LLM call that was dropped at the time limit is still observed in `stage="llm"`.
- Series with fixed labels start at 0. Series of `edge_query_requests_total` and
  `tool_executions_total` appear with their first event, which `rate()` cannot see.
- Percentiles are interpolated inside a bucket. Compare with a bucket boundary where possible.

### Python and process (`prometheus_client` defaults)

| Metric | Type | Meaning |
|---|---|---|
| `python_info` | gauge | Python version |
| `python_gc_objects_collected_total` | counter | Objects collected by the garbage collector |
| `python_gc_objects_uncollectable_total` | counter | Objects it could not collect |
| `python_gc_collections_total` | counter | Its runs |
| `process_cpu_seconds_total` | counter | CPU time of the API process |
| `process_resident_memory_bytes` | gauge | Its resident memory |
| `process_virtual_memory_bytes` | gauge | Its virtual memory |
| `process_start_time_seconds` | gauge | Its start time |
| `process_open_fds` | gauge | Its open file descriptors |
| `process_max_fds` | gauge | Their limit |

- `process_*` is read from `/proc`: present in the Linux container, missing when the API runs
  directly on macOS.
- Prometheus exports `process_*` about itself too. Always add `{job="intentflow"}`.
- The library also writes a `*_created` gauge with the creation time of each counter and histogram.

`up{job="intentflow"}` is recorded by Prometheus: 1 if the last scrape succeeded.

## Not exported

`orchestrator/monitoring/metrics_collector.py` defines the 16 metrics below, but the app never
creates that class, so **none of them exists in Prometheus**. The same holds for
`setup_prometheus_exporter()` and port 8001. Do not use them in a dashboard or a rule.

| Not exported | Use instead |
|---|---|
| `api_requests_total` | `edge_query_requests_total`, `tool_executions_total` |
| `api_errors_total` | `edge_query_errors_total` |
| `api_request_duration_seconds` | `edge_query_duration_seconds` |
| `embedding_duration_seconds`, `vector_search_duration_seconds`, `llm_fallback_duration_seconds` | `edge_stage_duration_seconds` with `stage="embed"`, `"search"`, `"llm"` |
| `intent_matches_total` | `edge_query_requests_total` by `source`. Intent IDs are not exported |
| `llm_fallback_rate` | `edge_stage_duration_seconds_count{stage="llm"}` / `edge_query_duration_seconds_count` |
| `cpu_usage_percent`, `memory_usage_bytes` | `process_cpu_seconds_total`, `process_resident_memory_bytes`: the API process, not the host |
| `stt_duration_seconds`, `tts_duration_seconds` | None. `/voice/infer` is not measured; its logs have the step times |
| `intent_confidence_score`, `llm_token_usage_total`, `active_connections`, `disk_usage_bytes` | None |

## Dashboards

Grafana loads the four files of `monitoring/grafana/dashboards/` by itself. No import is needed.

| Dashboard | Shows |
|---|---|
| Edge Cloud Tracing | Latency, stages, risk grades, sources, degraded ratio, blocks, tools |
| System Overview | Request rate, server error ratio, latency, errors by code, CPU and memory of the process, scrape target |
| Pipeline Performance | P50 and P95 of each stage against its budget, LLM calls over 1.2 s, average time by stage |
| Intent Analytics | Answers by source, LLM call ratio, risk grades, tools, degraded ratio, stored intent match rate |

A ratio panel is empty while there are no requests (0 / 0).

## Alerts

`monitoring/prometheus/alerts/intentflow_alerts.yml`. **Every threshold is provisional**: there is
no production traffic and no SLO. Review them once real traffic has been measured.

| Alert | Condition | Reason for the value |
|---|---|---|
| `IntentflowApiDown` critical | `up == 0` for 2 min | 8 missed scrapes |
| `EdgeServerErrors` warning / critical | 500, 503, 504 over 5% for 5 min / 10% for 2 min | Values of the previous rules. The contract has no error target, and nothing was measured |
| `EdgeDegradedAnswers` warning | Over 30% for 10 min | 3B in Phase 9 and 10: 0-22% per run |
| `EdgeDegradedAnswers` critical | Over 60% for 5 min | The rejected 7B model lost 56 of 89 answers (63%) to the time limit |
| `EdgeQuerySlow` warning | P95 over 1.75 s for 10 min | Contract 7.2: the stages add up to 1.65 s without the reserve; next bucket boundary. Measured P95 with stubbed retrieval: at most 1.22 s |
| `EdgeLlmOverBudget` warning | Over 30% of LLM calls longer than 1.2 s, for 10 min | Contract 7.2 limit. 3B in Phase 9 and 10: 0-21% per run; 7B: 90-95% |
| `EdgeRetrievalSlow` warning | P95 of `embed` or `search` over 150 ms for 10 min | Contract 7.2 budget. Measured with the real services on one computer: `search` always within it, `embed` within it up to 4 concurrent requests; at 8, 6-29% of the `embed` calls were over |

- Except for `EdgeRetrievalSlow`, the measurements come from one computer, sequential requests and written test utterances
  (`orchestrator/eval/reports/`), not from drivers. Some earlier runs had latency spikes in which
  30-100% of the LLM calls timed out. `EdgeLlmOverBudget` is meant to catch such a state.
- Under concurrent load the 3B model misses its limit far more often: with 2 requests at a time 86-89%
  of the LLM calls were over 1.2 s and 65-67% of the answers degraded, without a single HTTP error
  ([PHASE13_LOAD_TEST.md](../PHASE13_LOAD_TEST.md)). Such load should raise `EdgeLlmOverBudget` and
  `EdgeDegradedAnswers`, not `EdgeServerErrors`. The thresholds were not changed for it.
  `OLLAMA_NUM_PARALLEL` 2 or 4 does not avoid it ([PHASE14_PARALLEL_AND_INTENTS.md](../PHASE14_PARALLEL_AND_INTENTS.md)).
  With the shorter output of Phase 15, 28-33% of the LLM calls were over 1.2 s with 2 requests at a time
  and 72-83% with 4 ([PHASE15_LLM_LATENCY.md](../PHASE15_LLM_LATENCY.md)).
- Ratios and percentiles need 20 samples in 5 minutes. Below that only `IntentflowApiDown` can fire.
- Queries sent with `network_state: "DEGRADED"` get no LLM call and often a degraded answer, so a
  poor vehicle network raises `EdgeDegradedAnswers` too. Look at `EdgeLlmOverBudget` to tell them apart.
- A firing critical alert mutes the warning of the same name (`inhibit_rules`).
- There is no rule for STT, TTS, confidence, host CPU, memory or disk: the app does not export them.

### Changing a rule

CI runs both `promtool` commands on every pull request (job `prometheus-rules` in
`.github/workflows/ci.yml`), with the same Prometheus version. To run them before pushing:

```bash
docker run --rm -v "$PWD/monitoring/prometheus:/p:ro" --entrypoint promtool \
  prom/prometheus:v2.48.0 check rules /p/alerts/intentflow_alerts.yml
docker run --rm -v "$PWD/monitoring/prometheus:/p:ro" --entrypoint promtool \
  prom/prometheus:v2.48.0 test rules /p/alerts_test.yml
PYTHONPATH=.:orchestrator python -m pytest -q orchestrator/tests/test_monitoring_metrics.py
```

## Adding a metric

- Put it in `edge_metrics.py`, created once at import.
- Take label values from a fixed list. Never use an utterance, a reply, a slot value, a session ID
  or anything else a client can choose.
- Create the known label values at import, so that the first event is visible to `rate()`.
- Add it to the table above and to `APP_METRICS` in the test.

Notifications (Slack, Telegram) are described in the
[runbook](../OPERATIONAL_RUNBOOK.md#5-모니터링).
