# Production Deployment Checklist

## Pre-Deployment

### 1. Code Quality
- [ ] All tests passing (unit, integration, E2E)
- [ ] Test coverage ≥ 80%
- [ ] No critical or high-severity security vulnerabilities
- [ ] Code review completed
- [ ] Linting and formatting checks passed

### 2. Configuration
- [ ] Environment variables documented
- [ ] `.env.example` file created
- [ ] Secrets properly stored (not in git)
- [ ] Configuration validated for production environment
- [ ] API keys and credentials rotated

### 3. Performance
- [ ] `/voice/infer` p95 latency ≤ 1500ms
- [ ] Intent matching accuracy ≥ 85%
- [ ] LLM fallback rate ≤ 30%
- [ ] Load testing completed (concurrent users: 10, 50, 100)
- [ ] Resource usage optimized (CPU, Memory, Disk)

### 4. Monitoring & Logging
- [ ] Prometheus metrics configured
- [ ] Grafana dashboards deployed
- [ ] Alert rules configured and tested
- [ ] Slack webhook notifications working
- [ ] Structured logging enabled
- [ ] Distributed tracing configured

### 5. Security
- [ ] HTTPS enabled
- [ ] CORS configuration reviewed
- [ ] Rate limiting implemented
- [ ] Input validation on all endpoints
- [ ] SQL injection prevention
- [ ] XSS prevention
- [ ] CSRF protection (if applicable)
- [ ] Dependency vulnerability scan

### 6. Data & Backup
- [ ] Vector DB backup strategy defined
- [ ] Intent library versioned
- [ ] Database migration plan ready
- [ ] Rollback procedure documented

### 7. Documentation
- [ ] API documentation complete
- [ ] Deployment guide written
- [ ] Operational runbook created
- [ ] Troubleshooting guide prepared
- [ ] Architecture diagram updated

## Deployment

### 1. Infrastructure
- [ ] Production server provisioned
- [ ] Docker/K8s cluster ready
- [ ] Load balancer configured
- [ ] DNS records configured
- [ ] SSL certificates installed

### 2. Application Deployment
- [ ] Build pipeline successful
- [ ] Docker images tagged and pushed
- [ ] Environment variables set
- [ ] Services deployed
- [ ] Health checks passing

### 3. Monitoring Stack
- [ ] Prometheus deployed
- [ ] Grafana deployed
- [ ] AlertManager deployed
- [ ] Dashboards imported
- [ ] Alerts firing correctly

### 4. Smoke Tests
- [ ] `/health` endpoint responding
- [ ] `/config` endpoint responding
- [ ] `/voice/infer` processing requests
- [ ] Metrics being collected
- [ ] Logs being generated
- [ ] Alerts triggering as expected

## Post-Deployment

### 1. Validation
- [ ] All critical user journeys tested
- [ ] Performance metrics within SLA
- [ ] No error spikes in logs
- [ ] Monitoring dashboards showing healthy metrics
- [ ] User acceptance testing passed

### 2. Documentation
- [ ] Deployment notes recorded
- [ ] Known issues documented
- [ ] Post-deployment report created
- [ ] Team notified of go-live

### 3. Monitoring
- [ ] 24-hour monitoring period
- [ ] On-call engineer assigned
- [ ] Incident response plan activated
- [ ] Performance baselines established

## Rollback Plan

### Triggers
- Error rate > 10%
- p95 latency > 3000ms
- Service unavailable for > 5 minutes
- Critical security vulnerability discovered

### Steps
1. Revert to previous Docker image version
2. Restart services
3. Verify health checks
4. Monitor metrics for 15 minutes
5. Document rollback reason

## Success Criteria

- [ ] Zero critical bugs in first 24 hours
- [ ] Uptime ≥ 99.9%
- [ ] p95 latency ≤ 1500ms
- [ ] Error rate < 1%
- [ ] All monitoring alerts working
- [ ] Positive feedback from stakeholders

---

**Last Updated**: 2025-10-26
**Owner**: IntentFlow Team
