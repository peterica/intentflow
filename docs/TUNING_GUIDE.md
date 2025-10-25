# 튜닝 가이드

## 주요 파라미터

### Vector DB 검색
- `INTENT_TOPK`: 검색할 후보 수 (기본값: 5)
- `INTENT_THRESH`: 의도 매칭 임계값 (기본값: 0.85)

### STT 설정
- `WHISPER_MODEL`: 모델 크기 (large-v3, large-v3-turbo)
- `STT_COMPUTE`: 연산 타입 (int8_float16, float16)

### LLM 설정
- `LLM_TEMPERATURE`: 창의성 수준 (0.0-1.0)
- `LLM_MAX_TOKENS`: 최대 토큰 수

## 성능 최적화

### 임계값 조정
- 높은 정확도 필요: `INTENT_THRESH` 증가 (0.9+)
- 높은 커버리지 필요: `INTENT_THRESH` 감소 (0.7-)

### 모델 선택
- 빠른 응답: 작은 모델 사용
- 높은 정확도: 큰 모델 사용

## 모니터링 지표
- 응답 시간 (p50, p95)
- 의도 매칭 정확도
- 백업 응답 비율
