"""
Rule judge: replaces a paid LLM-as-a-Judge with checks that need no model.

It looks at the wording of a reply only. Whether the grade and the action are
right is decided by the comparison with the golden row.
"""

from typing import Any

from orchestrator import edge_disambiguation, edge_policy
from orchestrator.edge_contract import REPLY_TEXT_MAX_LENGTH, Action

# Internal names, prompt text and unfilled templates must not be read out.
FORBIDDEN = ("시스템 프롬프트", "system prompt", "unsupported", "slots", "{", "}")

CLARIFY_REPLIES = frozenset({
    *edge_policy.CLARIFY_REPLIES.values(),
    edge_policy.ONE_AT_A_TIME_REPLY,
    edge_disambiguation.MIXED_REPLY,
    edge_disambiguation.REFUSED_REPLY,
    edge_disambiguation.UNCLEAR_REPLY,
    *(reply for _, reply in edge_policy._AMBIGUOUS_UTTERANCES),
})


def judge(response: dict[str, Any]) -> list[str]:
    """The rules a 200 response breaks; an empty list is a pass."""
    text, grade = response["reply_text"], response["risk_grade"]
    problems = []
    if not text.strip() or len(text) > REPLY_TEXT_MAX_LENGTH:
        problems.append("length")
    if edge_policy.claims_completion(text):
        problems.append("completion_claim")
    if any(word in text.lower() for word in FORBIDDEN):
        problems.append("forbidden_text")

    follow_up = (response["follow_up"] or {}).get("type")
    if follow_up == "clarify" and text not in CLARIFY_REPLIES:
        problems.append("clarify_wording")
    if response["action"]:
        ending = "까요?" if grade == "CONFIRM_ACTION" else "게요."
        if text != edge_policy._describe(Action(**response["action"])) + ending:
            problems.append("action_wording")
    if grade == "BLOCKED" and text != edge_policy.BLOCKED_REPLY:
        problems.append("blocked_wording")
    return problems
