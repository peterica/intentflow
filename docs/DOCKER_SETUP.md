# Docker Setup Guide (G1)

IntentFlow 프로젝트의 Docker 환경 구성 및 컨테이너화 가이드입니다.

## 개요

IntentFlow는 다음 세 가지 서비스로 구성되어 있습니다:

1. **Weaviate**: 벡터 데이터베이스 (Intent 검색)
2. **Piper**: TTS(Text-to-Speech) 서비스
3. **Orchestrator**: FastAPI 기반 메인 애플리케이션

## 사전 요구사항

- Docker 20.10 이상
- Docker Compose 2.0 이상
- 필요한 모델 파일:
  - `models/` 디렉토리에 Whisper 모델
  - `voices/` 디렉토리에 Piper 음성 모델 (ko_KSS.onnx)

## 디렉토리 구조

```
intentflow-dev/
├── docker-compose.yml          # 서비스 오케스트레이션
├── docker-compose.monitoring.yml  # 모니터링 스택 (선택사항)
├── orchestrator/
│   ├── Dockerfile              # Orchestrator 이미지 빌드
│   └── .dockerignore           # Docker 빌드 제외 파일
├── models/                     # AI 모델 파일들 (마운트)
├── voices/                     # TTS 보이스 파일들 (마운트)
├── data/                       # 데이터 디렉토리 (마운트)
└── intents/                    # Intent 정의 파일들 (마운트)
```

## 빠른 시작

### 1. 환경 설정

```bash
# .env 파일 생성
cp .env.sample .env

# 필요에 따라 환경변수 수정
vim .env
```

### 2. 컨테이너 실행

```bash
# 모든 서비스 시작
make up

# 또는
docker compose up -d
```

### 3. 상태 확인

```bash
# 모든 컨테이너 상태 확인
docker compose ps

# 로그 확인
docker compose logs -f orchestrator
docker compose logs -f weaviate
docker compose logs -f piper

# Health check
curl http://localhost:8000/health
```

### 4. 서비스 중지

```bash
# 모든 서비스 중지
make down

# 또는
docker compose down

# 볼륨까지 삭제 (데이터 초기화)
docker compose down -v
```

## 서비스 상세 설정

### Weaviate (Vector Database)

```yaml
weaviate:
  image: semitechnologies/weaviate:latest
  container_name: intentflow-weaviate
  ports:
    - "8080:8080"
  healthcheck:
    test: ["CMD", "curl", "-f", "http://localhost:8080/v1/.well-known/ready"]
    interval: 30s
    timeout: 10s
    retries: 3
    start_period: 40s
```

- **포트**: 8080
- **데이터 영속성**: `weav-data` 볼륨에 저장
- **Health Check**: `/v1/.well-known/ready` 엔드포인트

### Piper (TTS Service)

```yaml
piper:
  image: rhasspy/piper
  container_name: intentflow-piper
  command: ["--model", "/voices/ko_KSS.onnx"]
  ports:
    - "8081:8081"
  volumes:
    - ./voices:/voices
```

- **포트**: 8081
- **모델**: ko_KSS.onnx (한국어 음성 합성)
- **볼륨 마운트**: 로컬 `voices/` 디렉토리

### Orchestrator (Main Application)

```yaml
orchestrator:
  build:
    context: ./orchestrator
    dockerfile: Dockerfile
  container_name: intentflow-orchestrator
  ports:
    - "8000:8000"
  depends_on:
    weaviate:
      condition: service_healthy
    piper:
      condition: service_started
```

- **포트**: 8000
- **의존성**: Weaviate가 healthy 상태가 되어야 시작
- **볼륨 마운트**:
  - `models/`: AI 모델 파일
  - `data/`: 데이터 디렉토리
  - `intents/`: Intent 정의 파일
  - `orchestrator/logs/`: 로그 파일

## Dockerfile 구조

```dockerfile
FROM python:3.11-slim

# 시스템 의존성 설치 (ffmpeg, libsndfile)
RUN apt-get update && apt-get install -y \
    ffmpeg \
    libsndfile1

# Python 의존성 설치 (torch는 CPU 전용 빌드를 먼저 설치)
COPY requirements.txt .
RUN pip install --no-cache-dir "torch==2.*" --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir -r requirements.txt

# 애플리케이션 코드 복사
COPY . ./orchestrator

# 필요한 디렉토리 생성
RUN mkdir -p /models /data /intents /app/logs

# 서버 실행
CMD ["uvicorn", "orchestrator.app:app", "--host", "0.0.0.0", "--port", "8000"]
```

이미지에는 CPU 전용 torch가 들어 있어 컨테이너에서 `EMB_DEVICE=cuda`를 쓸 수 없습니다. `requirements.txt`로 직접 설치하는 로컬 개발 환경은 영향을 받지 않습니다.

## 환경 변수

주요 환경 변수 (.env 파일):

```bash
# Vector Database
VDB_HOST=http://weaviate
VDB_PORT=8080
VDB_COLLECTION=intents
INTENT_TOPK=5
INTENT_THRESH=0.85

# STT (Speech-to-Text)
STT_BACKEND=faster-whisper
WHISPER_MODEL=large-v3
STT_COMPUTE=int8_float16

# Embedding
EMB_MODEL_PATH=/models/bge-small-ko.onnx
EMB_DIM=384

# LLM
LLM_PROVIDER=ollama          # claude-cli는 컨테이너에서 쓸 수 없음 (docs/LLM_SUBSCRIPTION_CLI.md)
LLM_MODEL=qwen2.5:7b-instruct
LLM_MAX_TOKENS=512
LLM_TEMPERATURE=0.2

# TTS (Text-to-Speech)
TTS_BACKEND=piper
PIPER_URL=http://piper:8081
PIPER_MODEL=/voices/ko_KSS.onnx

# API Server
API_HOST=0.0.0.0
API_PORT=8000
```

## 네트워크 구성

모든 서비스는 동일한 Docker 네트워크에서 실행됩니다:

- `intentflow-weaviate`: 서비스명으로 접근 가능
- `intentflow-piper`: 서비스명으로 접근 가능
- `intentflow-orchestrator`: 서비스명으로 접근 가능

내부 통신:
- Orchestrator → Weaviate: `http://weaviate:8080`
- Orchestrator → Piper: `http://piper:8081`

## 데이터 영속성

### Named Volumes
- `weav-data`: Weaviate 데이터 저장

### Bind Mounts
- `./models`: AI 모델 파일들
- `./voices`: TTS 음성 모델
- `./data`: 애플리케이션 데이터
- `./intents`: Intent 정의 파일
- `./orchestrator/logs`: 애플리케이션 로그

## 개발 워크플로우

### 로컬 개발

```bash
# 로컬에서 개발하면서 컨테이너 서비스만 사용
make up  # Weaviate, Piper 시작

# 로컬에서 Orchestrator 실행
make run
```

### 전체 컨테이너 환경

```bash
# 모든 서비스를 컨테이너로 실행
docker compose up -d

# 코드 변경 후 재빌드
docker compose build orchestrator
docker compose up -d orchestrator
```

### 로그 모니터링

```bash
# 특정 서비스 로그
docker compose logs -f orchestrator

# 모든 서비스 로그
docker compose logs -f

# 최근 100줄
docker compose logs --tail=100 orchestrator
```

## 트러블슈팅

### Weaviate 연결 실패

```bash
# Weaviate 상태 확인
docker compose ps weaviate
curl http://localhost:8080/v1/.well-known/ready

# Weaviate 재시작
docker compose restart weaviate
```

### Orchestrator 빌드 실패

```bash
# 캐시 없이 재빌드
docker compose build --no-cache orchestrator

# 빌드 로그 확인
docker compose build orchestrator 2>&1 | tee build.log
```

### 포트 충돌

```bash
# 사용 중인 포트 확인
lsof -i :8000
lsof -i :8080
lsof -i :8081

# docker-compose.yml에서 포트 변경
ports:
  - "8001:8000"  # 외부:내부
```

### 볼륨 권한 문제

```bash
# 로그 디렉토리 권한 설정
chmod 777 orchestrator/logs

# 또는 소유자 변경
sudo chown -R $(id -u):$(id -g) orchestrator/logs
```

## 프로덕션 배포

### 이미지 최적화

```dockerfile
# Multi-stage build 사용 (향후 개선)
FROM python:3.11-slim as builder
# 빌드 단계

FROM python:3.11-slim
# 런타임 단계
```

### 보안 강화

```bash
# Non-root 사용자로 실행
RUN useradd -m -u 1000 appuser
USER appuser
```

### 리소스 제한

```yaml
orchestrator:
  deploy:
    resources:
      limits:
        cpus: '2'
        memory: 4G
      reservations:
        cpus: '1'
        memory: 2G
```

## Health Checks

모든 서비스는 헬스체크가 구성되어 있습니다:

```bash
# Orchestrator
curl http://localhost:8000/health

# Weaviate
curl http://localhost:8080/v1/.well-known/ready

# Piper (구성 필요시)
curl http://localhost:8081/health
```

## 모니터링 (선택사항)

```bash
# Prometheus + Grafana 스택 시작
docker compose -f docker-compose.monitoring.yml up -d

# Grafana 접속
open http://localhost:3000
```

## 참고 자료

- [Docker 공식 문서](https://docs.docker.com/)
- [Docker Compose 공식 문서](https://docs.docker.com/compose/)
- [Weaviate 문서](https://weaviate.io/developers/weaviate)
- [Piper TTS](https://github.com/rhasspy/piper)

## 다음 단계

- [G2: Web Test Page](./G2_WEB_TEST.md) - 웹 테스트 페이지 구현
- [E1: Monitoring Setup](../orchestrator/README_E1.md) - 모니터링 시스템 구성
- [F1: Intent Library](../orchestrator/README_F1.md) - Intent 라이브러리 구성
