# IntentFlow Testing Guide

Docker 환경에서 IntentFlow를 테스트하기 위한 완전한 가이드입니다.

## 📋 목차

1. [사전 준비](#사전-준비)
2. [환경 설정](#환경-설정)
3. [Docker 환경 시작](#docker-환경-시작)
4. [서비스 상태 확인](#서비스-상태-확인)
5. [웹 인터페이스 테스트](#웹-인터페이스-테스트)
6. [API 직접 테스트](#api-직접-테스트)
7. [로그 확인](#로그-확인)
8. [트러블슈팅](#트러블슈팅)
9. [환경 종료](#환경-종료)

---

## 사전 준비

### 1. 필수 소프트웨어 확인

```bash
# Docker 버전 확인
docker --version
# 요구사항: Docker 20.10 이상

# Docker Compose 버전 확인
docker compose version
# 요구사항: Docker Compose 2.0 이상
```

### 2. 프로젝트 구조 확인

```bash
cd /Users/seodong-eok/workspace/intentflow-dev

# 디렉토리 구조 확인
ls -la
# 예상 출력: docker-compose.yml, .env, orchestrator/, web/, models/, voices/
```

### 3. 필요한 모델 파일 확인

```bash
# 모델 디렉토리 확인
ls -la models/
# 필요: Whisper 모델, BGE 임베딩 모델

# 음성 디렉토리 확인
ls -la voices/
# 필요: ko_KSS.onnx (Piper TTS 모델)
```

**모델 파일이 없는 경우**:
```bash
# models 디렉토리 생성
mkdir -p models voices

# 모델 다운로드는 별도 스크립트로 진행
# (모델 파일 위치는 프로젝트 설정에 따름)
```

---

## 환경 설정

### 1. 환경 변수 파일 설정

```bash
# .env.sample을 .env로 복사
cp .env.sample .env

# .env 파일 확인
cat .env
```

### 2. 주요 환경 변수 확인

```bash
# .env 파일에서 다음 값들을 확인
grep -E "(VDB_HOST|PIPER_URL|API_PORT)" .env
```

**예상 출력**:
```bash
VDB_HOST=http://weaviate
PIPER_URL=http://piper:8081
API_PORT=8000
```

### 3. 포트 충돌 확인

```bash
# 사용할 포트가 비어있는지 확인
lsof -i :8000  # Orchestrator
lsof -i :8080  # Weaviate
lsof -i :8081  # Piper
lsof -i :5500  # Web UI

# 포트가 사용 중이면 프로세스 종료
# kill -9 <PID>
```

---

## Docker 환경 시작

### 1. 전체 스택 시작

```bash
# 방법 1: Makefile 사용 (권장)
make up

# 방법 2: docker compose 직접 사용
docker compose up -d
```

**예상 출력**:
```
[+] Running 3/3
 ✔ Container intentflow-weaviate      Started
 ✔ Container intentflow-piper         Started
 ✔ Container intentflow-orchestrator  Started
```

### 2. 시작 대기

```bash
# 서비스 시작까지 30초 정도 대기
echo "Waiting for services to start..."
sleep 30
```

### 3. 컨테이너 상태 확인

```bash
# 방법 1: Makefile 사용
make ps

# 방법 2: docker compose 직접 사용
docker compose ps
```

**예상 출력**:
```
NAME                        IMAGE                              STATUS
intentflow-orchestrator     intentflow-dev-orchestrator        Up (healthy)
intentflow-piper           rhasspy/piper                       Up (healthy)
intentflow-weaviate        semitechnologies/weaviate:latest    Up (healthy)
```

---

## 서비스 상태 확인

### 1. Health Check (모든 서비스)

```bash
# 방법 1: Makefile 사용
make health

# 방법 2: 개별 확인
```

### 2. Orchestrator Health Check

```bash
curl -s http://localhost:8000/health | jq .
```

**예상 출력**:
```json
{
  "ok": true
}
```

### 3. Weaviate Health Check

```bash
curl -s http://localhost:8080/v1/.well-known/ready | jq .
```

**예상 출력**:
```json
{
  "ready": true
}
```

### 4. Piper Health Check

```bash
# Piper는 별도 health 엔드포인트가 없을 수 있음
# 컨테이너 상태로 확인
docker ps | grep piper
```

---

## 웹 인터페이스 테스트

### 1. 웹 서버 시작

```bash
# 새 터미널 탭에서 실행
make web

# 또는
python -m http.server -d web 5500
```

**예상 출력**:
```
Serving HTTP on 0.0.0.0 port 5500 (http://0.0.0.0:5500/) ...
```

### 2. 브라우저 접속

```bash
# 브라우저 자동 열기
open http://localhost:5500

# 또는 브라우저에서 직접 입력
# http://localhost:5500
```

### 3. 웹 UI 기능 테스트

#### 3.1 Health Check 테스트
1. 웹 페이지 하단 "Health Check" 링크 클릭
2. 새 탭에서 `{"ok": true}` 확인

또는 JavaScript 콘솔에서:
```javascript
// 브라우저 개발자 도구 > 콘솔
fetch('http://localhost:8000/health')
  .then(r => r.json())
  .then(console.log)
```

#### 3.2 설정 확인
1. "⚙️ 설정" 섹션 펼치기
2. API URL 확인: `http://localhost:8000`
3. Top K 값 확인: `5`

#### 3.3 음성 녹음 테스트
1. "🎤 녹음 시작" 버튼 클릭
2. 마이크 권한 허용
3. 간단한 문장 말하기 (예: "안녕하세요")
4. "⏹️ 녹음 중지" 버튼 클릭
5. 처리 대기 (~5-10초)
6. 결과 확인:
   - 사용자 음성: (인식된 텍스트)
   - Intent 후보: (매칭된 Intent 목록)
   - AI 응답: (생성된 응답)
   - 응답 음성: (TTS 오디오 재생)

#### 3.4 파일 업로드 테스트
1. "📁 파일 업로드" 버튼 클릭
2. 샘플 오디오 파일 선택
3. 결과 확인

#### 3.5 히스토리 테스트
1. 여러 번 테스트 실행
2. "📝 테스트 히스토리" 섹션 펼치기
3. 이력 항목 클릭하여 재조회
4. "내보내기" 버튼으로 JSON 다운로드

#### 3.6 다크 모드 테스트
1. 우측 상단 "🌙" 버튼 클릭
2. 테마 전환 확인
3. 페이지 새로고침 후 설정 유지 확인

---

## API 직접 테스트

### 1. 샘플 오디오 준비

```bash
# 샘플 오디오 파일이 있는 경우
# data/samples/ 디렉토리 확인
ls -la data/samples/

# 또는 간단한 테스트 오디오 생성 (macOS)
# say -o test.wav "안녕하세요"
```

### 2. Base64 인코딩

```bash
# 오디오 파일을 Base64로 인코딩
base64 -i test.wav | tr -d '\n' > test_audio_b64.txt

# 인코딩 확인 (첫 100자)
head -c 100 test_audio_b64.txt
```

### 3. API 요청

```bash
# POST 요청 준비
curl -X POST http://localhost:8000/voice/infer \
  -H "Content-Type: application/json" \
  -d '{
    "audio_format": "wav",
    "bytes": "'$(cat test_audio_b64.txt)'",
    "stream": false,
    "top_k": 5
  }' | jq .
```

### 4. 응답 확인

**예상 응답 구조**:
```json
{
  "final_transcript": "안녕하세요",
  "candidates": [
    {
      "id": "greeting_hello",
      "score": 0.95,
      "meta": {
        "reply_template": "안녕하세요! 무엇을 도와드릴까요?"
      }
    }
  ],
  "final_reply_text": "안녕하세요! 무엇을 도와드릴까요?",
  "tts_audio_b64": "UklGRn4..."
}
```

### 5. TTS 오디오 재생 테스트

```bash
# TTS 응답을 파일로 저장
echo '<응답의 tts_audio_b64 값>' | base64 -d > response.wav

# 오디오 재생 (macOS)
afplay response.wav
```

---

## 로그 확인

### 1. 실시간 로그 모니터링

```bash
# 방법 1: Makefile 사용
make logs

# 방법 2: docker compose 직접 사용
docker compose logs -f orchestrator

# 방법 3: 모든 서비스 로그
docker compose logs -f
```

### 2. 특정 서비스 로그

```bash
# Orchestrator 로그
docker compose logs orchestrator

# Weaviate 로그
docker compose logs weaviate

# Piper 로그
docker compose logs piper
```

### 3. 로그 필터링

```bash
# 에러만 확인
docker compose logs orchestrator | grep -i error

# 최근 100줄만
docker compose logs --tail=100 orchestrator

# 특정 시간 이후
docker compose logs --since=10m orchestrator
```

### 4. 로그 파일 확인

```bash
# Orchestrator 로컬 로그
cat orchestrator/logs/orchestrator.log | tail -100

# JSON 형식 로그 파싱
cat orchestrator/logs/orchestrator.log | jq .
```

---

## 트러블슈팅

### 문제 1: 컨테이너가 시작되지 않음

```bash
# 컨테이너 상태 확인
docker compose ps

# 실패한 컨테이너 로그 확인
docker compose logs <서비스명>

# 포트 충돌 확인
lsof -i :8000
lsof -i :8080
lsof -i :8081

# 해결: 포트 사용 중인 프로세스 종료
kill -9 <PID>

# 재시작
make down && make up
```

### 문제 2: Health Check 실패

```bash
# Orchestrator 로그 확인
docker compose logs orchestrator | tail -50

# 의존성 확인
docker compose ps

# Weaviate와 Piper가 healthy 상태인지 확인
curl http://localhost:8080/v1/.well-known/ready

# 재시작
docker compose restart orchestrator
```

### 문제 3: API 요청 실패

```bash
# 네트워크 확인
docker network ls
docker network inspect intentflow-dev_default

# 컨테이너 간 통신 확인
docker compose exec orchestrator ping weaviate
docker compose exec orchestrator ping piper

# 환경 변수 확인
docker compose exec orchestrator env | grep -E "(VDB|PIPER)"
```

### 문제 4: 음성 인식 실패

```bash
# STT 로그 확인
docker compose logs orchestrator | grep -i "stt\|whisper"

# 모델 파일 확인
docker compose exec orchestrator ls -la /models/

# 오디오 형식 확인
file test.wav
# 예상: RIFF (little-endian) data, WAVE audio
```

### 문제 5: TTS 응답 없음

```bash
# Piper 서비스 확인
docker compose ps piper

# Piper 로그 확인
docker compose logs piper | tail -50

# 음성 모델 확인
docker compose exec piper ls -la /voices/
```

### 문제 6: Intent 매칭 실패

```bash
# Weaviate 컬렉션 확인
curl http://localhost:8080/v1/schema | jq .

# Intent 데이터 확인
curl http://localhost:8080/v1/objects | jq .

# Intent 시드 (데이터가 없는 경우)
make seed
```

### 문제 7: 웹 UI에서 마이크 접근 불가

**원인**: HTTPS 필요 (localhost는 예외)

**해결**:
```bash
# localhost로 접속하는지 확인
echo "현재 URL: http://localhost:5500"

# 127.0.0.1이 아닌 localhost 사용
# ✅ http://localhost:5500
# ❌ http://127.0.0.1:5500
```

**또는 HTTPS 서버 사용**:
```bash
# mkcert 설치 (한 번만)
brew install mkcert
mkcert -install

# 인증서 생성
mkcert localhost

# HTTPS 서버 실행
python -m http.server -d web 5500 --bind localhost
```

---

## 환경 종료

### 1. 정상 종료

```bash
# 방법 1: Makefile 사용
make down

# 방법 2: docker compose 직접 사용
docker compose down
```

### 2. 완전 정리 (볼륨 포함)

```bash
# 방법 1: Makefile 사용
make clean

# 방법 2: docker compose 직접 사용
docker compose down -v
```

**주의**: 볼륨을 삭제하면 Weaviate 데이터도 함께 삭제됩니다.

### 3. 이미지까지 삭제

```bash
# 컨테이너 및 볼륨 삭제
docker compose down -v

# 이미지 삭제
docker rmi intentflow-dev-orchestrator
docker rmi semitechnologies/weaviate:latest
docker rmi rhasspy/piper
```

---

## 테스트 체크리스트

### ✅ 기본 테스트

- [ ] Docker 및 Docker Compose 버전 확인
- [ ] 필수 파일 존재 확인 (.env, models/, voices/)
- [ ] 포트 충돌 확인 및 해결
- [ ] `make up` 성공적 실행
- [ ] 모든 컨테이너 healthy 상태
- [ ] `make health` 모든 서비스 정상

### ✅ 웹 인터페이스 테스트

- [ ] 웹 서버 정상 시작 (http://localhost:5500)
- [ ] Health Check 성공
- [ ] 마이크 권한 허용 및 녹음 가능
- [ ] 음성 인식 결과 표시
- [ ] Intent 후보 표시
- [ ] AI 응답 표시
- [ ] TTS 오디오 재생
- [ ] 파일 업로드 기능 동작
- [ ] 히스토리 저장 및 조회
- [ ] 설정 저장 및 로드
- [ ] 다크 모드 전환

### ✅ API 테스트

- [ ] GET /health 성공 (200 OK)
- [ ] POST /voice/infer 성공 (200 OK)
- [ ] STT 정확한 텍스트 변환
- [ ] Intent 정확한 매칭
- [ ] TTS 정상 응답 생성
- [ ] 에러 처리 확인

### ✅ 로그 및 모니터링

- [ ] 로그 정상 출력
- [ ] 에러 로그 없음
- [ ] JSON 로그 파싱 가능
- [ ] 메트릭 수집 확인 (선택)

---

## 성능 확인

### 1. 응답 시간 측정

```bash
# API 응답 시간
time curl -X POST http://localhost:8000/voice/infer \
  -H "Content-Type: application/json" \
  -d @test_request.json
```

**목표**: p95 ≤ 1500ms

### 2. 메모리 사용량

```bash
# 컨테이너 리소스 사용량
docker stats --no-stream

# 개별 확인
docker stats intentflow-orchestrator --no-stream
docker stats intentflow-weaviate --no-stream
docker stats intentflow-piper --no-stream
```

### 3. 동시 요청 테스트

```bash
# Apache Bench (설치 필요)
ab -n 10 -c 2 -p test_request.json \
   -T application/json \
   http://localhost:8000/voice/infer
```

---

## 다음 단계

테스트가 성공적으로 완료되면:

1. **Intent 추가**: `intents/` 디렉토리에 새 Intent YAML 작성
2. **모델 최적화**: STT/TTS 모델 튜닝
3. **성능 모니터링**: Prometheus + Grafana 스택 추가
4. **프로덕션 배포**: 클라우드 환경 구성

---

## 참고 문서

- [DOCKER_SETUP.md](DOCKER_SETUP.md) - Docker 환경 상세 가이드
- [web/README.md](../web/README.md) - 웹 인터페이스 가이드
- [API_SPEC.md](API_SPEC.md) - API 명세서
- [ARCHITECTURE.md](ARCHITECTURE.md) - 시스템 아키텍처

---

## 지원

문제가 발생하면:
1. 로그 확인
2. 트러블슈팅 섹션 참고
3. GitHub Issues 등록
4. 팀 Slack 채널 문의
