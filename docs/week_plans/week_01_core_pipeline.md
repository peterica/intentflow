# Week 01 Plan: Core Pipeline 완성

**주제**: STT → TTS 전체 파이프라인 구축
**기간**: 2025-10-27 ~ 2025-10-31 (5일)
**목표**: `/voice/infer` API 엔드포인트 완성

---

## 📊 Overview

| 항목 | 내용 |
|------|------|
| **총 작업** | 6개 (B1~B6) |
| **우선순위** | 🔴 High (전체) |
| **예상 공수** | 5일 |
| **핵심 지표** | p95 < 1500ms, 정확도 ≥ 85% |

---

## 🎯 Objectives

1. **음성 입력 처리**: Whisper 기반 STT 구현 (B1)
2. **의미 검색**: 텍스트 임베딩 + 벡터 검색 (B2, B3)
3. **응답 생성**: 템플릿 렌더링 (B4)
4. **음성 출력**: Piper 기반 TTS 구현 (B5)
5. **파이프라인 통합**: 전체 API 완성 (B6)

---

## 📋 Tasks Breakdown

### B1: STT Infer
**Priority**: 🔴 High
**Effort**: 1일
**Dependencies**: A2 (완료 ✅)
**Owner**: Developer

**Description**:
- Whisper 모델을 사용한 음성 → 텍스트 변환
- Base64 인코딩된 WAV 파일 입력 처리
- 한국어 음성 인식 최적화

**Deliverables**:
- `orchestrator/svc_stt.py` - STT 서비스 구현
- `orchestrator/tests/test_stt.py` - 단위 테스트
- Whisper 모델 로딩 로직

**Definition of Done**:
- [ ] Base64 WAV 입력 → 정확한 텍스트 변환
- [ ] p95 레이턴시 < 1500ms
- [ ] 음성 인식 정확도 ≥ 85%
- [ ] 단위 테스트 커버리지 ≥ 80%

**Technical Notes**:
```python
# 예상 구조
class STTService:
    def __init__(self, model_name: str):
        self.model = whisper.load_model(model_name)

    def transcribe(self, audio_base64: str) -> str:
        # Base64 디코딩 → WAV → Whisper
        return transcribed_text
```

---

### B2: Embedding
**Priority**: 🔴 High
**Effort**: 0.5일
**Dependencies**: B1
**Owner**: Developer

**Description**:
- sentence-transformers를 사용한 텍스트 임베딩
- 다국어 지원 모델 선택 (ko-sroberta 등)
- 벡터 차원 최적화

**Deliverables**:
- `orchestrator/svc_embed.py` - 임베딩 서비스
- `orchestrator/tests/test_embed.py` - 단위 테스트

**Definition of Done**:
- [ ] 텍스트 → 벡터(768차원) 변환 성공
- [ ] 임베딩 레이턴시 < 100ms
- [ ] 모델 로딩 시간 < 5초
- [ ] 단위 테스트 통과

**Technical Notes**:
```python
from sentence_transformers import SentenceTransformer

class EmbeddingService:
    def __init__(self, model_name: str = "jhgan/ko-sroberta-multitask"):
        self.model = SentenceTransformer(model_name)

    def embed(self, text: str) -> List[float]:
        return self.model.encode(text).tolist()
```

---

### B3: Vector Search
**Priority**: 🔴 High
**Effort**: 1일
**Dependencies**: B2
**Owner**: Developer

**Description**:
- Weaviate 벡터 DB 연동
- 코사인 유사도 기반 Intent 후보 검색
- top_k 파라미터 지원

**Deliverables**:
- `orchestrator/svc_vector.py` - 벡터 검색 서비스
- `orchestrator/tests/test_vector.py` - 단위 테스트
- Weaviate 스키마 정의

**Definition of Done**:
- [ ] 벡터 → Intent 후보 검색 성공
- [ ] top_k=5 기준 검색 레이턴시 < 200ms
- [ ] Weaviate 연결 안정성 확보
- [ ] 검색 결과에 유사도 점수 포함

**Technical Notes**:
```python
import weaviate

class VectorSearchService:
    def __init__(self, weaviate_url: str):
        self.client = weaviate.Client(weaviate_url)

    def search(self, query_vector: List[float], top_k: int = 5) -> List[Dict]:
        # Weaviate nearVector 검색
        return search_results
```

---

### B4: Template Render
**Priority**: 🔴 High
**Effort**: 0.5일
**Dependencies**: B3
**Owner**: Developer

**Description**:
- Jinja2 템플릿 엔진 사용
- Intent의 reply_template → 최종 응답 텍스트 렌더링
- 동적 변수 치환 지원

**Deliverables**:
- `orchestrator/svc_template.py` - 템플릿 렌더링 로직
- `orchestrator/tests/test_template.py` - 단위 테스트

**Definition of Done**:
- [ ] reply_template → final_reply_text 변환 성공
- [ ] 동적 변수 치환 정상 동작
- [ ] 렌더링 레이턴시 < 10ms
- [ ] 에러 핸들링 구현

**Technical Notes**:
```python
from jinja2 import Template

class TemplateService:
    def render(self, template_str: str, variables: Dict) -> str:
        template = Template(template_str)
        return template.render(**variables)
```

---

### B5: TTS Synthesize
**Priority**: 🔴 High
**Effort**: 1일
**Dependencies**: B4
**Owner**: Developer

**Description**:
- Piper TTS를 사용한 텍스트 → 음성 변환
- 한국어 음성 합성
- Base64 인코딩된 WAV 출력

**Deliverables**:
- `orchestrator/svc_tts.py` - TTS 서비스
- `orchestrator/tests/test_tts.py` - 단위 테스트
- Piper 모델 설정

**Definition of Done**:
- [ ] 텍스트 → Base64 WAV 변환 성공
- [ ] p95 레이턴시 < 1500ms
- [ ] 음성 품질 확보 (자연스러운 발음)
- [ ] 단위 테스트 통과

**Technical Notes**:
```python
import piper

class TTSService:
    def __init__(self, model_path: str):
        self.model = piper.load_model(model_path)

    def synthesize(self, text: str) -> str:
        # 텍스트 → WAV → Base64
        return audio_base64
```

---

### B6: Orchestrate API
**Priority**: 🔴 High
**Effort**: 1일
**Dependencies**: B1, B2, B3, B4, B5
**Owner**: Developer

**Description**:
- `/voice/infer` 엔드포인트 구현
- 전체 파이프라인 통합 (STT → Embed → Search → Template → TTS)
- 에러 핸들링 및 로깅

**Deliverables**:
- `orchestrator/router_voice.py` - API 라우터 완성
- `orchestrator/tests/test_voice_api.py` - E2E 테스트
- API 문서 업데이트

**Definition of Done**:
- [ ] `/voice/infer` API 정상 동작
- [ ] 전체 파이프라인 p95 < 1500ms
- [ ] E2E 테스트 통과
- [ ] 에러 핸들링 구현
- [ ] 로깅 및 메트릭 수집

**API Specification**:
```yaml
POST /voice/infer
Request:
  audio_base64: string  # Base64 encoded WAV
  top_k: int (default: 5)

Response:
  intent_id: string
  confidence: float
  reply_text: string
  reply_audio_base64: string
  latency_ms: int
```

---

## 📅 Timeline

```
Day 1 (Mon): B1 - STT Infer
  └─ Whisper 모델 통합 및 테스트

Day 2 (Tue): B2 - Embedding
  └─ Sentence-transformers 통합

Day 3 (Wed): B3 - Vector Search
  └─ Weaviate 연동 및 검색 로직

Day 4 (Thu): B4 + B5
  ├─ AM: B4 - Template Render
  └─ PM: B5 - TTS Synthesize (Piper)

Day 5 (Fri): B6 - Orchestrate API
  └─ 전체 파이프라인 통합 및 E2E 테스트
```

---

## 🔗 Dependencies Graph

```
A2 (완료 ✅)
 │
 ├─→ B1 (STT)
 │    │
 │    ├─→ B2 (Embedding)
 │    │    │
 │    │    ├─→ B3 (Vector Search)
 │    │    │    │
 │    │    │    ├─→ B4 (Template)
 │    │    │    │    │
 │    │    │    │    └─→ B5 (TTS)
 │    │    │    │
 │    └────┴────┴────────→ B6 (Orchestrate)
 │
 └─→ (B1~B5 모두 완료 후 B6 시작)
```

---

## ⚠️ Risks & Mitigation

| 리스크 | 영향도 | 완화 방안 |
|--------|--------|-----------|
| Whisper 모델 로딩 시간 과다 | High | 모델 캐싱, 작은 모델(base) 사용 |
| Weaviate 연결 불안정 | Medium | Connection pooling, 재시도 로직 |
| TTS 레이턴시 초과 | High | Streaming 응답, 비동기 처리 검토 |
| 전체 파이프라인 p95 > 1500ms | Critical | 각 단계별 레이턴시 최적화, 병렬 처리 |
| 한국어 음성 인식 정확도 저하 | Medium | 모델 파인튜닝 또는 더 큰 모델 사용 |

---

## 📏 Success Metrics

### 필수 지표 (Must Have)
- ✅ `/voice/infer` API 정상 응답률 > 95%
- ✅ 전체 파이프라인 p95 레이턴시 < 1500ms
- ✅ Intent 매칭 정확도 ≥ 85%
- ✅ E2E 테스트 통과율 100%

### 목표 지표 (Nice to Have)
- 🎯 p95 레이턴시 < 1200ms
- 🎯 Intent 매칭 정확도 ≥ 90%
- 🎯 음성 인식 정확도 ≥ 90%

---

## 🧪 Testing Strategy

### Unit Tests
- 각 서비스(STT, Embed, Vector, Template, TTS) 개별 테스트
- 커버리지 ≥ 80%

### Integration Tests
- B1→B2→B3 파이프라인 통합 테스트
- B4→B5 렌더링+합성 통합 테스트

### E2E Tests
```bash
# 샘플 오디오로 전체 파이프라인 테스트
/dev-e2e audio:data/samples/hello.wav top_k:5
```

### Performance Tests
- 각 단계별 레이턴시 측정
- p50, p95, p99 분포 확인

---

## 📝 Review Checklist

- [ ] 모든 작업 DOD 충족
- [ ] 단위 테스트 통과 (커버리지 ≥ 80%)
- [ ] E2E 테스트 통과
- [ ] 성능 지표 달성 (p95 < 1500ms)
- [ ] 코드 리뷰 완료
- [ ] API 문서 업데이트
- [ ] 배포 가이드 작성

---

## 🚀 Next Steps (Week 02)

Week 01 완료 후 다음 작업 계획:
- **C1**: LLM Fallback (미매칭 시 백업 추론)
- **C2**: Parameter Tuning (INTENT_THRESH, TOPK 최적화)

---

**Generated**: 2025-10-26
**Last Updated**: 2025-10-26
**Status**: 📋 Planning
