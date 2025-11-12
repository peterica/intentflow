#!/bin/bash
# 테스트용 더미 모델 생성 스크립트
# 실제 모델 파일 없이 Docker 환경을 테스트할 수 있습니다.

set -e

echo "🧪 테스트용 더미 모델 생성 중..."

# 디렉토리 생성
mkdir -p models voices

# 더미 BGE 모델 생성 (Python 스크립트)
cat > /tmp/create_dummy_bge.py << 'EOF'
import numpy as np
import json
import os

# 더미 ONNX 모델 생성 (실제로는 ONNX 라이브러리 필요)
# 여기서는 간단히 바이너리 파일만 생성
model_path = "models/bge-small-ko.onnx"
print(f"Creating dummy BGE model at {model_path}")

# 더미 바이너리 데이터 생성
dummy_data = b"DUMMY_ONNX_MODEL" + b"\x00" * (1024 * 100)  # 100KB 더미 파일
with open(model_path, "wb") as f:
    f.write(dummy_data)

print(f"✓ Created {model_path} ({len(dummy_data)} bytes)")

# 설정 파일도 생성
config = {
    "model_type": "bge",
    "hidden_size": 384,
    "max_seq_length": 512,
    "vocab_size": 30000,
    "dummy": True
}

config_path = "models/bge-small-ko.json"
with open(config_path, "w") as f:
    json.dump(config, f, indent=2)

print(f"✓ Created {config_path}")
EOF

# 더미 Piper 모델 생성
cat > /tmp/create_dummy_piper.py << 'EOF'
import json

model_path = "voices/ko_KSS.onnx"
print(f"Creating dummy Piper model at {model_path}")

# 더미 바이너리 데이터 생성
dummy_data = b"DUMMY_PIPER_MODEL" + b"\x00" * (1024 * 50)  # 50KB 더미 파일
with open(model_path, "wb") as f:
    f.write(dummy_data)

print(f"✓ Created {model_path} ({len(dummy_data)} bytes)")

# JSON 설정 파일
config = {
    "audio": {
        "sample_rate": 22050
    },
    "espeak": {
        "voice": "ko"
    },
    "inference": {
        "noise_scale": 0.667,
        "length_scale": 1.0,
        "noise_w": 0.8
    },
    "dummy": True
}

config_path = "voices/ko_KSS.onnx.json"
with open(config_path, "w") as f:
    json.dump(config, f, indent=2)

print(f"✓ Created {config_path}")
EOF

# Python 스크립트 실행
echo "📝 BGE 더미 모델 생성..."
python3 /tmp/create_dummy_bge.py

echo "📝 Piper 더미 모델 생성..."
python3 /tmp/create_dummy_piper.py

# 생성된 파일 확인
echo ""
echo "✅ 더미 모델 생성 완료!"
echo ""
echo "생성된 파일:"
ls -lh models/ voices/
echo ""
echo "⚠️  경고: 이 모델들은 테스트용 더미입니다!"
echo "실제 음성 처리는 작동하지 않습니다."
echo ""
echo "다음 단계:"
echo "  1. make down && make up  # Docker 재시작"
echo "  2. 컨테이너가 정상 시작되는지 확인"
echo "  3. 실제 모델로 교체: ./scripts/download_models.sh"
echo ""
