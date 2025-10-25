# API 명세

## 음성 추론 API

### POST /voice/infer

음성 입력을 받아 의도를 파악하고 응답을 생성합니다.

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
