# IntentFlow Deployment Guide

## Prerequisites

### System Requirements

**Production Environment**:
- CPU: 4+ cores
- RAM: 8GB minimum, 16GB recommended
- Disk: 50GB SSD
- OS: Ubuntu 20.04+ or compatible Linux

**Software Dependencies**:
- Docker 20.10+
- Docker Compose 1.29+ (or Docker Compose V2)
- Python 3.9+
- Git

### External Services

- **Qdrant**: Vector database (self-hosted or cloud)
- **OpenAI API**: LLM fallback (requires API key)
- **Slack** (optional): Alert notifications

## Environment Variables

Create `.env` file in project root:

```bash
# API Configuration
API_HOST=0.0.0.0
API_PORT=8001

# Vector Database (Qdrant)
VDB_HOST=qdrant
VDB_PORT=6333
VDB_COLLECTION=intentflow_intents
VDB_TOPK=5
VDB_THRESHOLD=0.75

# STT (Speech-to-Text)
STT_BACKEND=whisper
STT_MODEL=base

# Embedding
EMBEDDING_DIM=384
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2

# LLM (Large Language Model)
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o-mini
OPENAI_API_KEY=sk-your-api-key-here

# TTS (Text-to-Speech)
TTS_BACKEND=gtts

# Intent Configuration
INTENT_THRESH=0.75
INTENT_TOPK=5

# Monitoring
PROMETHEUS_PORT=9090
GRAFANA_PORT=3000
ALERTMANAGER_PORT=9093

# Slack Alerts (optional)
ALERT_WEBHOOK_URL=https://hooks.slack.com/services/YOUR/WEBHOOK/URL
```

## Deployment Options

### Option 1: Docker Compose (Recommended for Small Deployments)

#### Step 1: Clone Repository

```bash
git clone https://github.com/your-org/intentflow.git
cd intentflow
```

#### Step 2: Configure Environment

```bash
cp .env.example .env
# Edit .env with your configuration
nano .env
```

#### Step 3: Build and Start Services

```bash
# Build images
docker-compose build

# Start all services
docker-compose up -d

# Start with monitoring stack
docker-compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d
```

The monitoring Compose file binds Grafana (3000), Prometheus (9090), and Alertmanager (9093) to `127.0.0.1` by default. Access them from the same host; use an explicit Compose port override if remote access is required.

#### Step 4: Verify Deployment

```bash
# Check service health
curl http://localhost:8001/health

# Check all containers
docker-compose ps

# View logs
docker-compose logs -f orchestrator
```

#### Step 5: Load Intents

```bash
# Intents are automatically loaded on startup
# Verify in vector DB
curl http://localhost:6333/collections/intentflow_intents
```

### Option 2: Kubernetes (Recommended for Production)

#### Step 1: Create Namespace

```bash
kubectl create namespace intentflow
```

#### Step 2: Create Secrets

```bash
# OpenAI API Key
kubectl create secret generic openai-credentials \
  --from-literal=OPENAI_API_KEY=sk-your-key \
  -n intentflow

# Slack Webhook (optional)
kubectl create secret generic slack-credentials \
  --from-literal=SLACK_WEBHOOK_URL=https://hooks.slack.com/... \
  -n intentflow
```

#### Step 3: Create ConfigMap

```bash
kubectl create configmap intentflow-config \
  --from-env-file=.env \
  -n intentflow
```

#### Step 4: Deploy Qdrant

```bash
kubectl apply -f k8s/qdrant-deployment.yaml -n intentflow
kubectl apply -f k8s/qdrant-service.yaml -n intentflow
```

#### Step 5: Deploy IntentFlow

```bash
kubectl apply -f k8s/intentflow-deployment.yaml -n intentflow
kubectl apply -f k8s/intentflow-service.yaml -n intentflow
```

#### Step 6: Deploy Monitoring Stack

```bash
kubectl apply -f k8s/prometheus-deployment.yaml -n intentflow
kubectl apply -f k8s/grafana-deployment.yaml -n intentflow
kubectl apply -f k8s/alertmanager-deployment.yaml -n intentflow
```

#### Step 7: Create Ingress

```bash
kubectl apply -f k8s/ingress.yaml -n intentflow
```

#### Step 8: Verify Deployment

```bash
# Check pods
kubectl get pods -n intentflow

# Check services
kubectl get svc -n intentflow

# Check logs
kubectl logs -f deployment/intentflow-orchestrator -n intentflow

# Test API
kubectl port-forward svc/intentflow 8001:8001 -n intentflow
curl http://localhost:8001/health
```

## Initial Setup

### 1. Load Intent Library

Intents are automatically loaded from `orchestrator/intents/` directory on startup.

To manually reload:

```bash
# Docker
docker-compose restart orchestrator

# Kubernetes
kubectl rollout restart deployment/intentflow-orchestrator -n intentflow
```

### 2. Configure Monitoring

```bash
# Access Grafana
http://localhost:3000
# Default credentials: admin/admin

# Import dashboards
# Dashboards are auto-provisioned from monitoring/grafana/dashboards/

# Configure Slack alerts
# Set ALERT_WEBHOOK_URL in .env (never commit it), then recreate the container:
docker compose -f docker-compose.monitoring.yml up -d alertmanager
# If it is empty, Alertmanager still runs but sends no notifications.
# For Telegram see docs/OPERATIONAL_RUNBOOK.md, "Alertmanager".
```

### 3. Test End-to-End

```bash
# Prepare test audio (base64-encoded WAV)
python3 scripts/test_voice_infer.py

# Or use curl
curl -X POST http://localhost:8001/voice/infer \
  -H "Content-Type: application/json" \
  -d '{
    "bytes": "base64-encoded-audio-data",
    "audio_format": "wav"
  }'
```

## Scaling

### Horizontal Scaling

**Docker Compose**:
```bash
docker-compose up -d --scale orchestrator=3
```

**Kubernetes**:
```bash
kubectl scale deployment/intentflow-orchestrator --replicas=3 -n intentflow
```

### Auto-scaling (Kubernetes)

```yaml
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: intentflow-hpa
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: intentflow-orchestrator
  minReplicas: 2
  maxReplicas: 10
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 70
```

## Updates and Rollbacks

### Rolling Update

```bash
# Docker Compose
docker-compose pull
docker-compose up -d

# Kubernetes
kubectl set image deployment/intentflow-orchestrator \
  orchestrator=intentflow:v0.2.0 -n intentflow
```

### Rollback

```bash
# Docker Compose
git checkout v0.1.0
docker-compose up -d

# Kubernetes
kubectl rollout undo deployment/intentflow-orchestrator -n intentflow
```

## Backup and Recovery

### Backup

```bash
# Backup Qdrant collection
curl -X POST http://localhost:6333/collections/intentflow_intents/snapshots

# Backup intent library (already in git)
git tag -a v0.1.0 -m "Production release"
git push origin v0.1.0
```

### Recovery

```bash
# Restore Qdrant collection
curl -X PUT http://localhost:6333/collections/intentflow_intents/snapshots/upload \
  -H "Content-Type: application/json" \
  -d @snapshot.json

# Restore intent library
git checkout v0.1.0
docker-compose restart orchestrator
```

## Monitoring and Observability

### Grafana Dashboards

Access: `http://localhost:3000`

**Dashboards**:
1. System Overview
2. Pipeline Performance
3. Intent Analytics
4. Edge Cloud Tracing

### Prometheus Metrics

Access: `http://localhost:9090`

**Key Metrics**: see [METRICS_GUIDE.md](monitoring/METRICS_GUIDE.md)

### AlertManager

Access: `http://localhost:9093`

**Configured Alerts**: see [METRICS_GUIDE.md](monitoring/METRICS_GUIDE.md#alerts)

## Troubleshooting

### Service Won't Start

```bash
# Check logs
docker-compose logs orchestrator

# Common issues:
# 1. Port already in use
# 2. Environment variables not set
# 3. Qdrant not accessible
```

### Intent Matching Not Working

```bash
# Check vector DB
curl http://localhost:6333/collections/intentflow_intents

# Verify intents loaded
curl http://localhost:8001/metrics | grep intent_matches
```

### High Latency

```bash
# Check component timings
docker-compose logs orchestrator | grep duration_ms

# Review Grafana Pipeline Performance dashboard
```

## Security Considerations

### Production Hardening

1. **Use HTTPS**: Configure SSL/TLS certificates
2. **Secure API Keys**: Use secrets management (Vault, K8s Secrets)
3. **Network Policies**: Restrict inter-service communication
4. **Rate Limiting**: Implement API rate limits
5. **Input Validation**: Already implemented in schema validation
6. **Regular Updates**: Keep dependencies up to date

### Firewall Rules

```bash
# Allow only necessary ports
# - 443 (HTTPS)
# - 8001 (API - if not behind proxy)
# Block direct access to internal services (Qdrant, Prometheus, etc.)
```

---

**Last Updated**: 2025-10-26
**For Support**: Contact DevOps team or see OPERATIONAL_RUNBOOK.md
