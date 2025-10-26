# IntentFlow Operational Runbook

## System Overview

IntentFlow is a voice-based intent recognition and response system with the following components:

- **FastAPI Application**: Main orchestrator (`app.py`)
- **Pipeline**: STT → Embedding → Vector Search → Template Render → TTS
- **Monitoring**: Prometheus + Grafana + AlertManager
- **Logging**: Structured logging with distributed tracing

## Quick Reference

### Service URLs

```
Production:
- API: https://intentflow.production.com
- Grafana: https://grafana.intentflow.production.com
- Prometheus: https://prometheus.intentflow.production.com

Staging:
- API: https://intentflow.staging.com
- Grafana: https://grafana.intentflow.staging.com
```

### Key Metrics

| Metric | Threshold | Action |
|--------|-----------|--------|
| Error rate | > 5% | Investigate immediately |
| p95 latency | > 2000ms | Check component timings |
| LLM fallback rate | > 35% | Review intent coverage |
| CPU usage | > 80% | Scale up resources |
| Memory usage | > 85% | Check for memory leaks |

## Common Operations

### 1. Check Service Health

```bash
# Health check
curl https://intentflow.production.com/health

# Expected response:
{
  "ok": true,
  "service": "IntentFlow Orchestrator",
  "version": "0.1.0"
}
```

### 2. View Configuration

```bash
curl https://intentflow.production.com/config

# Returns non-sensitive config info
```

### 3. Restart Services

```bash
# Docker Compose
docker-compose restart orchestrator

# Kubernetes
kubectl rollout restart deployment/intentflow-orchestrator
```

### 4. View Logs

```bash
# Docker
docker-compose logs -f orchestrator --tail=100

# Kubernetes
kubectl logs -f deployment/intentflow-orchestrator --tail=100

# Filter by level
kubectl logs deployment/intentflow-orchestrator | grep ERROR
```

### 5. Check Metrics

```bash
# Prometheus metrics
curl https://intentflow.production.com/metrics

# Key metrics to watch:
# - api_requests_total
# - api_errors_total
# - api_request_duration_seconds
# - intent_matches_total
```

## Troubleshooting

### High Error Rate

**Symptoms**: Error rate > 5% for 5+ minutes

**Diagnosis**:
1. Check Grafana System Overview dashboard
2. Review error logs: `kubectl logs -f deployment/intentflow | grep ERROR`
3. Check component health (STT, Vector DB, LLM)

**Resolution**:
```bash
# Check which component is failing
curl https://intentflow.production.com/metrics | grep errors

# Restart if needed
kubectl rollout restart deployment/intentflow-orchestrator
```

### High Latency

**Symptoms**: p95 latency > 2000ms

**Diagnosis**:
1. Check Grafana Pipeline Performance dashboard
2. Identify slow component (STT, Embedding, Vector Search, TTS, LLM)
3. Check resource usage (CPU, Memory)

**Resolution**:
```bash
# Check component timings
kubectl logs deployment/intentflow | grep "duration_ms"

# If LLM is slow:
# - Check OpenAI API status
# - Review fallback handler configuration

# If Vector search is slow:
# - Check Qdrant health
# - Review collection size
# - Consider scaling Qdrant
```

### High Fallback Rate

**Symptoms**: LLM fallback rate > 35%

**Diagnosis**:
1. Check intent matching confidence scores
2. Review recent user queries
3. Identify missing intents

**Resolution**:
```bash
# Check fallback metrics
kubectl logs deployment/intentflow | grep fallback_source

# Review intent library
# Add missing intents to orchestrator/intents/
# Redeploy with updated intents
```

### Vector DB Connection Issues

**Symptoms**: "VectorServiceError" in logs

**Diagnosis**:
```bash
# Check Qdrant health
curl http://qdrant.production.com:6333/health

# Check connection from orchestrator
kubectl exec -it deployment/intentflow -- curl http://qdrant:6333/health
```

**Resolution**:
```bash
# Restart Qdrant
kubectl rollout restart deployment/qdrant

# Verify collection exists
curl http://qdrant.production.com:6333/collections/intentflow_intents
```

### LLM API Errors

**Symptoms**: "OpenAI API error" in logs

**Diagnosis**:
```bash
# Check OpenAI API status
curl https://status.openai.com

# Verify API key
kubectl get secret openai-credentials -o yaml
```

**Resolution**:
```bash
# Rotate API key if needed
kubectl create secret generic openai-credentials \
  --from-literal=OPENAI_API_KEY=sk-new-key \
  --dry-run=client -o yaml | kubectl apply -f -

# Restart orchestrator
kubectl rollout restart deployment/intentflow-orchestrator
```

### Memory Leak

**Symptoms**: Memory usage continuously increasing

**Diagnosis**:
```bash
# Check memory usage over time
kubectl top pods | grep intentflow

# Review memory metrics in Grafana
# Look for memory_usage_bytes trend
```

**Resolution**:
```bash
# Restart service to clear memory
kubectl rollout restart deployment/intentflow-orchestrator

# If persistent, investigate code:
# - Check for unclosed connections
# - Review caching mechanisms
# - Profile memory usage
```

## Monitoring & Alerts

### Grafana Dashboards

1. **System Overview**
   - Request rate and error rate
   - Latency percentiles (P50, P95, P99)
   - Active connections

2. **Pipeline Performance**
   - Component-wise latency breakdown
   - Throughput analysis

3. **Intent Analytics**
   - Top matched intents
   - Confidence distribution
   - Fallback trends

### Alert Rules

| Alert | Threshold | Severity |
|-------|-----------|----------|
| HighErrorRate | >5% for 5min | Critical |
| HighLatency | p95 >2000ms for 10min | Warning |
| HighFallbackRate | >35% for 15min | Warning |
| ServiceDown | Health check fails | Critical |
| HighCPU | >80% for 10min | Warning |
| HighMemory | >85% for 5min | Critical |

### Slack Notifications

Alerts are sent to: `#intentflow-alerts`

## Maintenance

### Regular Tasks

**Daily**:
- Review Grafana dashboards
- Check error logs
- Verify alert health

**Weekly**:
- Review performance trends
- Analyze intent coverage
- Update intent library if needed

**Monthly**:
- Review and rotate API keys
- Update dependencies
- Perform security scan
- Review and optimize resource usage

### Backup & Recovery

**Vector DB Backup**:
```bash
# Backup Qdrant collection
curl -X POST http://qdrant:6333/collections/intentflow_intents/snapshots
```

**Intent Library Backup**:
```bash
# Version controlled in git
git tag -a v0.1.0 -m "Production release"
git push origin v0.1.0
```

## Escalation

### Severity Levels

**P0 (Critical)**:
- Service down
- Data loss
- Security breach
- Escalate immediately to: Lead Engineer

**P1 (High)**:
- Error rate > 10%
- Degraded performance
- Escalate within 1 hour to: On-call Engineer

**P2 (Medium)**:
- Moderate performance degradation
- Non-critical errors
- Escalate within 4 hours to: Team Lead

**P3 (Low)**:
- Minor issues
- Feature requests
- Handle during business hours

### Contact Information

- **On-call Engineer**: [Slack: @on-call]
- **Team Lead**: [Slack: @team-lead]
- **DevOps**: [Slack: #devops-support]

## Emergency Procedures

### Service Outage

1. Check health endpoint
2. Review Grafana dashboards
3. Check infrastructure (K8s, Docker)
4. Review recent deployments
5. Rollback if necessary
6. Notify stakeholders
7. Post-mortem after resolution

### Data Breach

1. Isolate affected systems
2. Notify security team immediately
3. Preserve logs and evidence
4. Follow security incident response plan
5. Notify affected users if required

---

**Last Updated**: 2025-10-26
**Maintained By**: IntentFlow DevOps Team
