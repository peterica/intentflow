# IntentFlow Web Test Interface

웹 기반 음성 AI 테스트 인터페이스입니다.

## 기능

### 🎤 음성 녹음
- 브라우저에서 직접 음성 녹음
- 실시간 녹음 타이머 표시
- 고품질 오디오 캡처 (16kHz, mono, noise suppression)

### 📁 파일 업로드
- 오디오 파일 업로드 지원
- 다양한 오디오 형식 지원 (WAV, MP3, OGG, WebM)

### 📊 결과 표시
- 음성 인식 결과 (STT)
- Intent 후보 목록 및 스코어
- AI 응답 텍스트
- TTS 음성 재생
- 상세 정보 (선택적)

### ⚙️ 설정
- API URL 변경 가능
- Top K 값 조정
- Intent 후보 표시 토글
- 상세 정보 표시 토글
- 응답 자동 재생 설정

### 📝 히스토리
- 최근 50개 테스트 이력 저장
- 이력 클릭으로 재조회
- 이력 전체 삭제
- JSON 형식으로 내보내기

### 🌓 다크 모드
- 라이트/다크 테마 전환
- 설정 자동 저장

## 파일 구조

```
web/
├── index.html       # 메인 HTML 구조
├── styles.css       # CSS 스타일링 (다크 모드 포함)
├── app.js           # 메인 JavaScript 로직
├── config.js        # 설정 파일
└── README.md        # 이 문서
```

## 사용 방법

### 1. 서버 시작

```bash
# 방법 1: Makefile 사용 (권장)
make web

# 방법 2: Python 직접 실행
python -m http.server -d web 5500

# 방법 3: Docker 환경
make up  # IntentFlow 전체 스택 시작
```

### 2. 브라우저 접속

```
http://localhost:5500
```

### 3. 음성 테스트

**녹음 방식:**
1. "녹음 시작" 버튼 클릭
2. 마이크 권한 허용
3. 음성 녹음 (타이머 확인)
4. "녹음 중지" 버튼 클릭
5. 자동으로 API 전송 및 결과 표시

**파일 업로드 방식:**
1. "파일 업로드" 버튼 클릭
2. 오디오 파일 선택
3. 자동으로 API 전송 및 결과 표시

### 4. 설정 조정

1. "⚙️ 설정" 클릭하여 펼치기
2. 원하는 값 조정
3. 자동으로 LocalStorage에 저장

### 5. 히스토리 관리

1. "📝 테스트 히스토리" 클릭하여 펼치기
2. 이력 항목 클릭으로 재조회
3. "전체 삭제"로 히스토리 삭제
4. "내보내기"로 JSON 파일 다운로드

## API 통신

### 엔드포인트

**Health Check:**
```
GET /health
```

**Voice Inference:**
```
POST /voice/infer
Content-Type: application/json

{
  "audio_format": "webm",
  "bytes": "base64_encoded_audio",
  "stream": false,
  "top_k": 5
}
```

### 응답 형식

```json
{
  "final_transcript": "사용자 음성 텍스트",
  "candidates": [
    {
      "id": "intent_id",
      "score": 0.92,
      "meta": {...}
    }
  ],
  "final_reply_text": "AI 응답 텍스트",
  "tts_audio_b64": "base64_encoded_audio"
}
```

## 브라우저 요구사항

- **최소 요구사항:**
  - Chrome 60+ / Firefox 55+ / Safari 11+ / Edge 79+
  - JavaScript 활성화
  - LocalStorage 지원

- **권장 환경:**
  - Chrome 최신 버전
  - HTTPS 환경 (마이크 권한)

- **필수 권한:**
  - 마이크 접근 권한 (녹음 기능 사용 시)

## 주요 기능 설명

### 음성 녹음

```javascript
// 16kHz, mono, noise suppression
const stream = await navigator.mediaDevices.getUserMedia({
  audio: {
    sampleRate: 16000,
    channelCount: 1,
    echoCancellation: true,
    noiseSuppression: true
  }
});
```

### 로컬 저장

```javascript
// Settings
localStorage.setItem('intentflow_settings', JSON.stringify(settings));

// History (최근 50개)
localStorage.setItem('intentflow_history', JSON.stringify(history));

// Theme
localStorage.setItem('intentflow_theme', theme);
```

### 오디오 처리

```javascript
// Blob → Base64
const base64 = await blobToBase64(audioBlob);

// Base64 → Blob (TTS 재생)
const audioBlob = base64ToBlob(base64Audio, 'audio/wav');
const audioUrl = URL.createObjectURL(audioBlob);
```

## 트러블슈팅

### 마이크 권한 오류

```
마이크 접근 권한이 필요합니다.
```

**해결 방법:**
1. 브라우저 설정에서 마이크 권한 확인
2. HTTPS 환경에서 실행 (localhost는 예외)
3. 브라우저 재시작

### API 연결 실패

```
API 오류: Failed to fetch
```

**해결 방법:**
1. Orchestrator 서비스 실행 확인: `make up`
2. Health Check 확인: http://localhost:8000/health
3. API URL 설정 확인 (설정 > API URL)
4. CORS 설정 확인 (Docker 환경)

### 오디오 재생 실패

```
Base64 decode error
```

**해결 방법:**
1. TTS 서비스 정상 동작 확인
2. 브라우저 콘솔에서 상세 오류 확인
3. 오디오 형식 지원 확인

## 성능 최적화

### 로딩 속도
- CSS/JS 파일 크기 최소화
- 이미지 미사용 (아이콘은 이모지)
- 필요한 라이브러리만 로드

### 메모리 관리
- 히스토리 최대 50개 제한
- 오디오 URL 적절한 해제 (URL.revokeObjectURL)
- 녹음 스트림 적절한 종료

### 사용자 경험
- 로딩 상태 표시
- 오류 메시지 명확히
- 응답 자동 재생 옵션
- 다크 모드 지원

## 보안 고려사항

### 클라이언트 측
- XSS 방지: textContent 사용
- Base64 검증
- 파일 형식 검증

### 서버 측
- API 인증 (필요시 추가)
- Rate limiting
- 입력 검증

## 개발 환경

### 로컬 개발

```bash
# 웹 서버 시작
make web

# 또는
python -m http.server -d web 5500
```

### Docker 환경

```bash
# 전체 스택 시작
docker compose up -d

# 웹 브라우저
open http://localhost:5500
```

### 라이브 리로드 (선택사항)

```bash
# live-server 설치
npm install -g live-server

# 실행
cd web && live-server --port=5500
```

## 확장 가능성

### 추가 가능한 기능
- [ ] 웹소켓 스트리밍
- [ ] 실시간 음성 인식 표시
- [ ] 파형 시각화
- [ ] 다국어 지원
- [ ] 키보드 단축키
- [ ] 음성 필터/효과
- [ ] 배치 테스트
- [ ] 통계 대시보드

### 커스터마이징
- `config.js`: API 설정 변경
- `styles.css`: UI 스타일 변경
- `app.js`: 기능 추가/수정

## 참고 자료

- [Web Audio API](https://developer.mozilla.org/en-US/docs/Web/API/Web_Audio_API)
- [MediaRecorder API](https://developer.mozilla.org/en-US/docs/Web/API/MediaRecorder)
- [Fetch API](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API)
- [LocalStorage](https://developer.mozilla.org/en-US/docs/Web/API/Window/localStorage)

## 라이선스

이 프로젝트는 IntentFlow 프로젝트의 일부입니다.
