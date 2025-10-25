import os, httpx
from typing import List, Dict

class VectorService:
    def __init__(self):
        self.base = os.getenv("VDB_HOST","http://localhost") + ":" + os.getenv("VDB_PORT","8080")
        self.collection = os.getenv("VDB_COLLECTION","intents")

    def search(self, vec, top_k=5) -> List[Dict]:
        # TODO: Weaviate 쿼리로 교체
        return [{"id":"greet","score":0.92,"meta":{"reply_template":"안녕하세요! 무엇을 도와드릴까요?"}}]

    def render_reply(self, hit: dict, text: str) -> str:
        return hit["meta"].get("reply_template","")
