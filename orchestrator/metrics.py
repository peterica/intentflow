import time
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

class MetricsCollector:
    def __init__(self):
        self.request_count = 0
        self.response_times = []
        self.intent_scores = []
        
    def record_request(self, response_time: float, intent_score: float = None):
        """요청 메트릭 기록"""
        self.request_count += 1
        self.response_times.append(response_time)
        if intent_score is not None:
            self.intent_scores.append(intent_score)
            
    def get_stats(self) -> Dict[str, Any]:
        """현재 통계 반환"""
        if not self.response_times:
            return {"requests": 0}
            
        response_times = sorted(self.response_times)
        p50 = response_times[len(response_times) // 2]
        p95 = response_times[int(len(response_times) * 0.95)]
        
        stats = {
            "requests": self.request_count,
            "response_time_p50": p50,
            "response_time_p95": p95,
            "avg_response_time": sum(response_times) / len(response_times)
        }
        
        if self.intent_scores:
            stats["avg_intent_score"] = sum(self.intent_scores) / len(self.intent_scores)
            stats["backup_rate"] = len([s for s in self.intent_scores if s < 0.85]) / len(self.intent_scores)
            
        return stats

# 전역 메트릭 수집기
metrics = MetricsCollector()
