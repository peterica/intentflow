import re
from typing import List

def should_clarify(text: str) -> bool:
    """명확하지 않은 입력인지 판단"""
    # 너무 짧은 입력
    if len(text.strip()) < 2:
        return True
    
    # 의미없는 소음이나 반복
    if re.match(r'^[가-힣]{1,2}$', text.strip()):
        return True
        
    return False

def clarify_reply(text: str) -> str:
    """명확하지 않은 입력에 대한 응답"""
    if len(text.strip()) < 2:
        return "죄송해요, 다시 말씀해 주시겠어요?"
    
    return "무엇을 도와드릴까요?"
