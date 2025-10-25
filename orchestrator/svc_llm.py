import os

class LLMService:
    def __init__(self):
        self.backend = os.getenv("LLM_BACKEND","ollama")
        self.model = os.getenv("LLM_MODEL","qwen2.5:7b-instruct")

    def backoff(self, user_text: str) -> str:
        # TODO: 실제 LLM 호출(ollama/httpx) 구현
        return f"(LLM) 요청을 이해했어요: {user_text}"
