# API 명세

## 음성 추론 API

### POST /voice/infer

음성 입력을 받아 의도를 파악하고 응답을 생성합니다.

`VOICE_API_KEYS`가 비어 있으면 로컬 웹 데모를 위해 인증 없이 동작합니다. 값이 설정되면 키를 쉼표로 구분해 읽고, 쓸 키가 하나도 없어도 요청을 `401`로 거절합니다. `Authorization: Bearer <키>`가 없거나 틀리면 본문을 파싱하기 전에 `401`과 `WWW-Authenticate: Bearer`를 보냅니다. 키를 설정한 환경에서는 헤더를 보내지 않는 기본 웹 데모 대신 API 클라이언트를 사용합니다. 서버 오류는 발화나 예외 원문 없이 고정된 `500` 메시지로 응답합니다.

#### 요청 (VoiceInferRequest)
```json
{
  "audio_format": "wav",
  "bytes": "base64_encoded_audio_data",
  "stream": false,
  "top_k": 5
}
```

#### 응답 (VoiceInferResponse)
```json
{
  "final_transcript": "사용자 음성의 텍스트 변환 결과",
  "candidates": [
    {
      "id": "intent_id",
      "score": 0.92,
      "meta": {
        "reply_template": "응답 템플릿"
      }
    }
  ],
  "final_reply_text": "최종 응답 텍스트",
  "tts_audio_b64": "base64_encoded_response_audio"
}
```

## 헬스체크 API

### GET /health
서비스 상태를 확인합니다.

#### 응답
```json
{
  "ok": true
}
```
