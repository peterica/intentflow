import os, httpx, tempfile, base64

class TTSService:
    def __init__(self):
        self.url = os.getenv("PIPER_URL","http://localhost:8081")

    def speak(self, text: str) -> bytes:
        # rhasspy/piper 컨테이너는 stdin/text 방식이 기본. 간단화를 위해 mock.
        # 운영 시 piper HTTP 래퍼 or 로컬 piper 파이썬 호출 사용.
        return b"WAV_BYTES_PLACEHOLDER"
