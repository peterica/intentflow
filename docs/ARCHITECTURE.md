# IntentFlow 아키텍처

## 개요
IntentFlow는 음성 입력을 받아 의도를 파악하고 적절한 응답을 생성하는 음성 AI 파이프라인입니다.

## 시스템 구성
- **STT (Speech-to-Text)**: 음성을 텍스트로 변환
- **Embedding**: 텍스트를 벡터로 변환
- **Vector DB**: 의도 검색을 위한 벡터 데이터베이스
- **LLM**: 의도가 불분명할 때의 백업 응답 생성
- **TTS (Text-to-Speech)**: 응답 텍스트를 음성으로 변환

## 데이터 플로우
1. 음성 입력 → STT → 텍스트
2. 텍스트 → Embedding → 벡터
3. 벡터 → Vector DB 검색 → 의도 후보들
4. 의도 매칭 → 응답 템플릿 또는 LLM 백업
5. 응답 텍스트 → TTS → 음성 출력
