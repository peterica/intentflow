# Week 01 Plan – IntentFlow Pipeline Foundation

## 📋 Overview

**Week**: 01
**Theme**: "파이프라인 기초 완성 (Config → STT → Embedding)"
**Period**: 2025-10-27 ~ 2025-10-31 (5 days)
**Tasks**: 3 (A2, B1, B2)
**Total Effort**: ~3.5 days
**Priority**: 🔴 Critical (Core pipeline blocking)

## 🎯 Objectives

- Config 관리 시스템 완성 (.env, YAML 설정 파일)
- STT 모듈 구현 및 검증 (Whisper 기반)
- Embedding 파이프라인 구축 (텍스트 → 벡터)
- 전체 파이프라인 통합 테스트 (오디오 입력 → 벡터 출력)

## 📦 Tasks

### A2: Config Setup
**Title**: 설정 관리 시스템 구축
**Description**: .env/config 관리
**Priority**: 🔴 Critical
**Effort**: 1 day
**Owner**: Dev
**Status**: 🔄 In Progress (완료 목표)
**Dependencies**: None

**Deliverables**:
- `config/settings.py` – 설정 로더 및 검증
- `.env.example` – 환경 변수 템플릿
- `config/models.yaml` – 모델 설정 (STT, Embedding, TTS)
- `config/app.yaml` – 애플리케이션 설정
- `tests/test_config.py` – 설정 검증 테스트

**Definition of Done (DOD)**:
- ✅ `.env` 파일 로드 및 파싱 (python-dotenv)
- ✅ YAML 설정 파일 로드 및 검증 (Pydantic 모델)
- ✅ 필수 환경 변수 누락 시 명확한 에러 메시지
- ✅ 설정값 타입 검증 (str, int, float, bool)
- ✅ 기본값 제공 (fallback defaults)
- ✅ 테스트 커버리지 ≥ 90%

**Technical Approach**:
```python
# config/settings.py
from pydantic import BaseSettings, Field

class AppConfig(BaseSettings):
    # API Keys
    openai_api_key: str = Field(..., env="OPENAI_API_KEY")

    # Model Settings
    stt_model: str = Field("whisper-1", env="STT_MODEL")
    embedding_model: str = Field("text-embedding-3-small", env="EMBEDDING_MODEL")

    # Performance
    max_workers: int = Field(4, env="MAX_WORKERS")
    request_timeout: int = Field(30, env="REQUEST_TIMEOUT")

    class Config:
        env_file = ".env"
        case_sensitive = False
```

**Risks**:
- ⚠️ 환경 변수 누락으로 인한 런타임 에러 (Mitigation: 검증 강화)

---

### B1: STT Infer
**Title**: Speech-to-Text 추론 모듈
**Description**: 오디오 → 텍스트 변환
**Priority**: 🔴 Critical
**Effort**: 1.5 days
**Owner**: Dev
**Status**: ⏳ Pending
**Dependencies**: A2 (Config Setup)

**Deliverables**:
- `src/stt/whisper_client.py` – Whisper API 클라이언트
- `src/stt/audio_utils.py` – 오디오 전처리 유틸리티
- `src/api/endpoints/stt.py` – `/stt/infer` REST endpoint
- `tests/test_stt.py` – 단위 테스트
- `tests/fixtures/sample_audio.wav` – 테스트용 오디오 샘플
- `scripts/test_stt.sh` – E2E 테스트 스크립트

**Definition of Done (DOD)**:
- ✅ Base64 인코딩된 WAV/MP3 파일 입력 → 정확한 텍스트 출력
- ✅ 한국어/영어 음성 인식 정확도 ≥ 85%
- ✅ p95 응답 시간 ≤ 800ms
- ✅ 에러 핸들링 완료:
  - 빈 오디오 파일 (400 Bad Request)
  - 잘못된 포맷 (415 Unsupported Media Type)
  - OpenAI API 실패 (502 Bad Gateway + 재시도)
- ✅ 로깅 및 메트릭 수집 (응답 시간, 성공률)
- ✅ 테스트 커버리지 ≥ 80%

**Technical Approach**:
```python
# src/stt/whisper_client.py
class WhisperClient:
    def __init__(self, config: AppConfig):
        self.api_key = config.openai_api_key
        self.model = config.stt_model
        self.timeout = config.request_timeout

    def transcribe(self, audio_base64: str, language: str = "auto") -> dict:
        """
        Args:
            audio_base64: Base64 encoded audio (WAV/MP3)
            language: Language hint ("ko", "en", "auto")

        Returns:
            {
                "text": "transcribed text",
                "language": "detected language",
                "confidence": 0.95
            }
        """
        # 1. Base64 디코딩 → BytesIO
        # 2. OpenAI Whisper API 호출
        # 3. 응답 파싱 및 반환
```

**Risks**:
- 🔴 Whisper API 레이턴시 변동성 (외부 서비스 의존)
  - **Mitigation**: 타임아웃 설정, 재시도 로직, 로컬 모델 백업 옵션 검토
- 🟡 한국어 정확도 목표치 미달 가능성
  - **Mitigation**: 언어 힌트 제공, 프롬프트 엔지니어링

---

### B2: Embedding
**Title**: 텍스트 임베딩 모듈
**Description**: 텍스트 → 벡터 변환
**Priority**: 🔴 Critical
**Effort**: 1 day
**Owner**: Dev
**Status**: ⏳ Pending
**Dependencies**: B1 (STT Infer)

**Deliverables**:
- `src/embedding/embedder.py` – 임베딩 클라이언트
- `src/embedding/cache.py` – 임베딩 캐시 레이어
- `src/api/endpoints/embed.py` – `/embed` REST endpoint
- `tests/test_embedding.py` – 단위 테스트
- `config/embedding_config.yaml` – 임베딩 모델 설정

**Definition of Done (DOD)**:
- ✅ 한국어/영어 텍스트 → 1536차원 벡터 출력 (OpenAI text-embedding-3-small)
- ✅ 배치 처리 지원 (최대 16개 텍스트 동시 임베딩)
- ✅ p95 응답 시간 ≤ 300ms
- ✅ 캐싱 전략 구현:
  - Redis 캐시 (선택적, fallback: in-memory LRU)
  - TTL 1시간
  - 동일 텍스트 중복 임베딩 방지
- ✅ 에러 핸들링 (API 실패, 빈 텍스트, 길이 초과)
- ✅ 테스트 커버리지 ≥ 85%

**Technical Approach**:
```python
# src/embedding/embedder.py
class Embedder:
    def __init__(self, config: AppConfig, cache: Optional[Cache] = None):
        self.api_key = config.openai_api_key
        self.model = config.embedding_model
        self.cache = cache or InMemoryCache(maxsize=1000)

    def embed(self, texts: List[str]) -> np.ndarray:
        """
        Args:
            texts: List of text strings to embed

        Returns:
            np.ndarray of shape [len(texts), 1536]
        """
        # 1. 캐시 조회 (hit → 즉시 반환)
        # 2. Cache miss → OpenAI API 배치 호출
        # 3. 캐시 저장 및 반환

    def embed_single(self, text: str) -> np.ndarray:
        """Single text embedding (uses cache)"""
        return self.embed([text])[0]
```

**Risks**:
- 🟡 OpenAI API 비용 증가
  - **Mitigation**: 캐싱 우선 구현, 비용 모니터링, 오픈소스 모델 백업 검토
- 🟡 캐싱 전략 복잡도 증가
  - **Mitigation**: 단순 LRU 캐시로 시작, Redis는 선택적 추가

---

## 📅 Timeline

### Day 1 (Mon 10/27)
- **Morning**: A2 완료 (설정 검증 및 테스트)
- **Afternoon**: B1 설계 및 Whisper API 연동 시작

### Day 2 (Tue 10/28)
- **Morning**: B1 오디오 전처리 및 API 클라이언트 구현
- **Afternoon**: B1 에러 핸들링 및 단위 테스트

### Day 3 (Wed 10/29)
- **Morning**: B1 E2E 테스트 및 성능 검증
- **Afternoon**: B1 완료, B2 설계 시작

### Day 4 (Thu 10/30)
- **Morning**: B2 OpenAI Embedding API 연동
- **Afternoon**: B2 캐싱 전략 구현 (LRU 캐시)

### Day 5 (Fri 10/31)
- **Morning**: B2 배치 처리 및 테스트
- **Afternoon**: A2→B1→B2 전체 파이프라인 통합 테스트

---

## 🔗 Dependency Graph

```mermaid
graph TD
    A2[A2: Config Setup 🔄] --> B1[B1: STT Infer ⏳]
    B1 --> B2[B2: Embedding ⏳]

    style A2 fill:#ffa500
    style B1 fill:#ff6b6b
    style B2 fill:#ff6b6b
```

**Critical Path**: A2 → B1 → B2 (순차 진행 필수, 병렬화 불가)

**Blockers**:
- A2가 Day 1 오전 중 완료되지 않으면 B1 착수 지연
- B1 완료 지연 시 B2 착수 불가

---

## ⚠️ Risks & Mitigation

### 🔴 High Risk

**R1: A2 완료 지연으로 인한 B1 착수 불가**
- **Impact**: 전체 일정 1일 지연 가능성
- **Probability**: Medium (A2는 이미 🔄 진행 중)
- **Mitigation**:
  - A2 진행 상황 Day 1 오전 점검
  - A2 완료 기준 명확화 (최소 DOD 충족)
  - 필요 시 A2 범위 축소 (핵심 설정만 우선 완료)
- **Owner**: Dev + PL

**R2: Whisper API 레이턴시 SLA 미달**
- **Impact**: p95 ≤ 800ms 목표 미달
- **Probability**: Medium
- **Mitigation**:
  - OpenAI API 엔드포인트 지역 설정 최적화
  - 타임아웃 및 재시도 로직 구현
  - 로컬 Whisper 모델 백업 옵션 검토 (Week 02)
- **Owner**: Dev

### 🟡 Medium Risk

**R3: OpenAI API 비용 예상 초과**
- **Impact**: 예산 압박, 테스트 제약
- **Probability**: Low-Medium
- **Mitigation**:
  - 캐싱 전략 우선 구현 (B2)
  - API 호출 수 모니터링 및 로깅
  - 비용 알림 설정 (OpenAI 대시보드)
- **Owner**: Dev

**R4: 한국어 STT 정확도 목표치 미달**
- **Impact**: 사용자 경험 저하
- **Probability**: Low
- **Mitigation**:
  - 언어 힌트 제공 (language="ko")
  - 다양한 테스트 케이스 준비 (방언, 노이즈)
  - 정확도 측정 기준 명확화
- **Owner**: Dev + QA

---

## 🧪 Review Metrics

### Performance Targets
- **A2**: 설정 로드 시간 < 100ms
- **B1**: `/stt/infer` p95 ≤ 800ms
- **B2**: `/embed` p95 ≤ 300ms
- **통합 파이프라인** (A2→B1→B2): p95 ≤ 1100ms

### Quality Targets
- **A2**: 테스트 커버리지 ≥ 90%
- **B1**: STT 정확도 ≥ 85% (한국어/영어 혼합)
- **B2**: 테스트 커버리지 ≥ 85%
- **전체**: 평균 테스트 커버리지 ≥ 85%

### Success Criteria
- ✅ A2, B1, B2 모두 DOD 충족
- ✅ 오디오 파일 입력 → 벡터 출력 E2E 테스트 성공
- ✅ 성능 목표치 달성 (p95 ≤ 1100ms)
- ✅ 모든 테스트 통과 (단위 + 통합)

### Exit Criteria (Week 01 → Week 02 진입 조건)
- ✅ A2 상태: 🔄 → ✅
- ✅ B1 상태: ⏳ → ✅
- ✅ B2 상태: ⏳ → ✅
- ✅ 통합 테스트 스크립트 작성 및 실행 성공
- ✅ 성능 메트릭 수집 및 목표치 달성 확인

---

## 📌 Notes

- **Config Dependency**: A2 완료가 B1의 선행 조건이므로 Day 1 오전 집중 완료 필요
- **Testing Strategy**: 각 모듈별 단위 테스트 + 전체 통합 테스트 (Day 5)
- **Next Week Preview**: Week 02에서는 B3 (Vector Search) 구현 예정
- **Documentation**: 각 모듈 README 및 API 문서 작성 (inline docstring)

---

## 📝 Change Log

| 날짜         | 작성자    | 내용               |
| ---------- | ------ | ---------------- |
| 2025-10-25 | Claude | Week 01 Plan 초기 작성 |
