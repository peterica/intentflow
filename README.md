# IntentFlow

로컬 음성→의도→응답→음성 파이프라인(학습/실험용).

## Quickstart

1) 모델/보이스 파일을 `models/`, `voices/`에 배치  
2) `.env.sample` → `.env` 복사 후 파라미터 조정  
3) `make up`  # Weaviate, Piper, Orchestrator 컨테이너 기동  
4) `make seed`  # seed.yaml → VDB 업서트(추후 구현)  
5) `curl http://localhost:8000/health`  

## API

- `POST /voice/infer` : 오디오(Base64) → 텍스트/의도/응답/오디오(b64)

## 프로젝트 구조

```
intentflow/
├─ docs/                    # 문서
├─ orchestrator/           # FastAPI 백엔드
├─ web/                    # 프론트엔드 데모
├─ intents/                # 의도 정의 및 임포트
├─ models/                 # AI 모델 파일들
├─ voices/                 # TTS 보이스 파일들
├─ data/samples/           # 샘플 데이터
└─ docker-compose.yml      # 컨테이너 설정
```

## 개발 환경 설정

```bash
# 가상환경 생성 및 의존성 설치
make venv && make deps

# 로컬 개발 서버 실행
make run

# 웹 데모 실행
make web
```

## Docker 환경

```bash
# 컨테이너 기동
make up

# 컨테이너 중지
make down
```
