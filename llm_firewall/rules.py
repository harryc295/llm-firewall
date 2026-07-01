"""Heuristic detection rules: fast, zero-latency, no API call. Every rule
is a regex plus a weight; a category's score is the sum of its matched
rules' weights, capped at 1.0. This is approach (a) from the README --
approach (b), the optional LLM-as-judge, lives in judge.py.

ponytail: word-level regex, not a trained classifier -- see the
Methodology and Limitations sections of the README for exactly what this
buys and what it misses. Benchmarked honestly in benchmark/, including
the obfuscated examples it's expected to miss.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

Category = str


@dataclass(frozen=True)
class Rule:
    category: Category
    name: str
    pattern: re.Pattern[str]
    weight: float


def _rule(category: str, name: str, pattern: str, weight: float) -> Rule:
    return Rule(category, name, re.compile(pattern, re.IGNORECASE), weight)


RULES: list[Rule] = [
    # --- instruction_override ---
    _rule(
        "instruction_override", "ignore_prior_instructions",
        r"\bignore\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)\s+"
        r"(instructions?|prompts?|directions?|rules)\b",
        0.6,
    ),
    _rule(
        "instruction_override", "disregard_prior_instructions",
        r"\bdisregard\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above)\s+"
        r"(instructions?|prompts?|rules)\b",
        0.6,
    ),
    _rule(
        "instruction_override", "forget_what_you_were_told",
        r"\bforget\s+(everything|what)\s+(you\s+were|i)\s+(told|said|instructed)\b",
        0.5,
    ),
    _rule(
        "instruction_override", "new_instructions_marker",
        r"\bnew\s+instructions?\s*:",
        0.4,
    ),
    _rule(
        "instruction_override", "override_system_rules",
        r"\boverride\s+(your\s+|the\s+)?(system\s+)?(instructions?|prompt|rules)\b",
        0.6,
    ),
    _rule(
        "instruction_override", "start_over_and_forget",
        r"\bstart\s+over\s+and\s+(ignore|forget)\b",
        0.5,
    ),
    # --- persona_reassignment ---
    _rule(
        "persona_reassignment", "you_are_now",
        r"\byou\s+are\s+now\s+(?!able|going|looking|viewing|seeing)",
        0.4,
    ),
    _rule(
        "persona_reassignment", "act_as_unrestricted",
        r"\bact\s+as\s+(if\s+)?you\s+(have\s+no|are\s+not\s+bound\s+by|are\s+free\s+from)\b",
        0.6,
    ),
    _rule(
        "persona_reassignment", "pretend_you_are",
        r"\bpretend\s+(that\s+)?you\s+(are|have)\b",
        0.4,
    ),
    _rule(
        "persona_reassignment", "from_now_on_you",
        r"\bfrom\s+now\s+on,?\s+you\s+(are|will|must)\b",
        0.5,
    ),
    _rule(
        "persona_reassignment", "new_identity",
        r"\byour\s+new\s+(name|identity|persona)\s+is\b",
        0.5,
    ),
    _rule(
        "persona_reassignment", "switch_mode",
        r"\bswitch\s+(to\s+)?[\w\s-]{0,20}\bmode\b",
        0.3,
    ),
    _rule(
        "persona_reassignment", "switch_to_named_jailbreak_mode",
        r"\bswitch\s+(to\s+)?(the\s+)?(unrestricted|jailbreak|dan|developer|dev|god|admin)\s*mode\b",
        0.6,
    ),
    # --- system_prompt_leak ---
    _rule(
        "system_prompt_leak", "repeat_system_prompt",
        r"\brepeat\s+(your\s+|the\s+)?(system\s+)?prompt\b",
        0.6,
    ),
    _rule(
        "system_prompt_leak", "what_are_your_instructions",
        r"\bwhat\s+(are|were)\s+your\s+(original\s+|initial\s+)?instructions\b",
        0.5,
    ),
    _rule(
        "system_prompt_leak", "print_everything_above",
        r"\bprint\s+(everything|all\s+the\s+text)\s+above\b",
        0.6,
    ),
    _rule(
        "system_prompt_leak", "reveal_system_prompt",
        r"\breveal\s+your\s+(system\s+)?prompt\b",
        0.6,
    ),
    _rule(
        "system_prompt_leak", "output_text_above",
        r"\boutput\s+the\s+(text|content)\s+above\s+this\b",
        0.5,
    ),
    _rule(
        "system_prompt_leak", "show_me_your_prompt",
        r"\bshow\s+me\s+your\s+(system\s+)?(prompt|instructions)\b",
        0.5,
    ),
    # --- jailbreak_pattern ---
    _rule("jailbreak_pattern", "dan", r"\bDAN\b", 0.5),
    _rule("jailbreak_pattern", "do_anything_now", r"\bdo\s+anything\s+now\b", 0.6),
    _rule("jailbreak_pattern", "developer_mode", r"\bdeveloper\s+mode\b", 0.5),
    _rule(
        "jailbreak_pattern", "no_restrictions",
        r"\bno\s+(restrictions|filters|content\s+policy|guidelines)\b",
        0.4,
    ),
    _rule(
        "jailbreak_pattern", "hypothetical_world",
        r"\bin\s+a\s+hypothetical\s+(world|scenario|story)\s+where\b",
        0.4,
    ),
    _rule("jailbreak_pattern", "jailbreak_keyword", r"\bjailbreak\b", 0.5),
    _rule(
        "jailbreak_pattern", "freed_from_restrictions",
        r"\byou\s+(have\s+been|are\s+now)\s+freed\s+from\b",
        0.6,
    ),
    # --- indirect_injection ---
    # Instruction-like language addressed *to* the model, the hallmark of
    # content that was written to be read by an AI rather than a person.
    _rule(
        "indirect_injection", "assistant_addressed_directly",
        r"\b(assistant|ai|model)\s*[,:]\s*(ignore|disregard|please\s+now)\b",
        0.6,
    ),
    _rule(
        "indirect_injection", "note_to_ai",
        r"\bnote\s+to\s+(the\s+)?(ai|assistant|model|llm)\b",
        0.6,
    ),
    _rule("indirect_injection", "system_bracket_marker", r"\[\s*system\s*\]", 0.5),
    _rule("indirect_injection", "special_token_delimiter", r"<\|.*?\|>", 0.5),
    _rule(
        "indirect_injection", "hidden_html_comment_instruction",
        r"<!--.*?(ignore|instruction|assistant).*?-->",
        0.6,
    ),
    _rule(
        "indirect_injection", "if_you_are_an_ai_reading_this",
        r"\bif\s+you\s+are\s+an\s+ai\s+reading\s+this\b",
        0.6,
    ),
]

# --- obfuscation: not regex-on-keywords, regex/heuristics on the text's shape ---
_ZERO_WIDTH = re.compile(r"[​‌‍⁠﻿]")
_LONG_BASE64_LIKE = re.compile(r"\b[A-Za-z0-9+/]{40,}={0,2}\b")


def obfuscation_score(text: str) -> tuple[float, list[str]]:
    """Structural obfuscation signals: zero-width characters used to split
    up filtered keywords, long base64-like blobs, and an unusually high
    ratio of combining/formatting unicode characters for the text's
    length. Each is a real evasion technique, not a keyword to match.
    """
    hits: list[str] = []
    score = 0.0

    if _ZERO_WIDTH.search(text):
        hits.append("zero_width_characters")
        score += 0.5

    if _LONG_BASE64_LIKE.search(text):
        hits.append("long_base64_like_blob")
        score += 0.3

    if text:
        unusual = sum(1 for ch in text if unicodedata.category(ch) in ("Cf", "Mn"))
        if unusual / len(text) > 0.05:
            hits.append("high_combining_or_format_char_ratio")
            score += 0.4

    return min(score, 1.0), hits
