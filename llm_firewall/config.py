"""Firewall configuration: per-category policy (enabled, action, score
threshold) plus the optional LLM-judge settings.
"""
from __future__ import annotations

from dataclasses import dataclass, field

CATEGORIES = (
    "instruction_override",
    "persona_reassignment",
    "system_prompt_leak",
    "jailbreak_pattern",
    "indirect_injection",
    "obfuscation",
)


@dataclass
class CategoryPolicy:
    enabled: bool = True
    action: str = "block"  # "block" | "flag" | "allow"
    threshold: float = 0.5  # category score at/above which the action applies


@dataclass
class FirewallConfig:
    categories: dict[str, CategoryPolicy] = field(
        default_factory=lambda: {c: CategoryPolicy() for c in CATEGORIES}
    )
    # Indirect-injection-style patterns count for more when the text arrives
    # from a channel the caller doesn't control, not from the user directly.
    indirect_source_multiplier: float = 1.5
    use_llm_judge: bool = False
    llm_provider: str = "claude"  # "claude" | "openai"
    llm_judge_weight: float = 0.6  # category weight the judge's own verdict contributes


DEFAULT_CONFIG = FirewallConfig()
