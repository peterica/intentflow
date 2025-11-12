#!/bin/bash
# IntentFlow 모델 다운로드 스크립트
# 필요한 AI 모델들을 자동으로 다운로드합니다.

set -e

echo "🚀 IntentFlow 모델 다운로드 시작..."

# 디렉토리 생성
mkdir -p models voices

# 색상 정의
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# 1. Piper TTS 한국어 모델 다운로드
echo ""
echo "📦 1/2: Piper TTS 한국어 모델 다운로드 중..."
if [ -f "voices/ko_KSS.onnx" ]; then
    echo -e "${GREEN}✓ ko_KSS.onnx 이미 존재합니다.${NC}"
else
    echo "다운로드 중: ko_KSS.onnx (~35MB)"
    # Piper 공식 릴리즈에서 다운로드
    curl -L "https://huggingface.co/rhasspy/piper-voices/resolve/main/ko/ko_KR/kss/medium/ko_KR-kss-medium.onnx" \
         -o "voices/ko_KSS.onnx" \
         --progress-bar

    # JSON 설정 파일도 다운로드
    curl -L "https://huggingface.co/rhasspy/piper-voices/resolve/main/ko/ko_KR/kss/medium/ko_KR-kss-medium.onnx.json" \
         -o "voices/ko_KSS.onnx.json" \
         --progress-bar

    echo -e "${GREEN}✓ Piper TTS 모델 다운로드 완료${NC}"
fi

# 2. BGE 임베딩 모델 다운로드 안내
echo ""
echo "📦 2/2: BGE 임베딩 모델 준비..."
if [ -f "models/bge-small-ko.onnx" ]; then
    echo -e "${GREEN}✓ bge-small-ko.onnx 이미 존재합니다.${NC}"
else
    echo -e "${YELLOW}⚠️  BGE 임베딩 모델 수동 설치 필요${NC}"
    echo ""
    echo "BGE 모델은 ONNX 변환이 필요합니다."
    echo ""
    echo "옵션 1: 사전 변환된 모델 사용 (권장)"
    echo "  - Hugging Face에서 ONNX 버전 검색"
    echo "  - 또는 팀에서 제공하는 사전 변환 모델 사용"
    echo ""
    echo "옵션 2: 직접 변환 (Python 필요)"
    echo "  1. pip install optimum[onnxruntime]"
    echo "  2. optimum-cli export onnx --model BAAI/bge-small-ko models/bge-small-ko"
    echo ""
    echo "옵션 3: 테스트용 더미 생성"
    echo "  ./scripts/create_dummy_models.sh"
    echo ""
fi

# Whisper 모델 안내
echo ""
echo "📦 Whisper STT 모델 정보:"
echo "  - 모델: large-v3 (.env에 설정됨)"
echo "  - 첫 실행 시 자동 다운로드 (~3GB)"
echo "  - 다운로드 시간: 약 2-10분"
echo ""

# 디렉토리 권한 확인
echo "📁 디렉토리 권한 확인..."
ls -la models/ voices/

echo ""
echo -e "${GREEN}✅ 모델 다운로드 프로세스 완료!${NC}"
echo ""
echo "다음 단계:"
echo "  1. BGE 모델을 models/bge-small-ko.onnx에 배치"
echo "  2. make down && make up  # Docker 재시작"
echo "  3. docker logs -f intentflow-orchestrator  # 로그 확인"
echo ""
