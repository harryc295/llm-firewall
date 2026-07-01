"""llm-firewall: a prompt injection detection and input sanitisation
layer for LLM applications.

    import llm_firewall as firewall

    result = firewall.check(user_input, context=system_prompt)
    if result.blocked:
        raise firewall.InjectionDetected(result)

`check()` uses a module-level default Firewall with the default config.
For custom policy (per-category action/threshold, LLM-judge mode), build
your own Firewall:

    from llm_firewall import Firewall, FirewallConfig, CategoryPolicy

    config = FirewallConfig(categories={
        "jailbreak_pattern": CategoryPolicy(action="flag", threshold=0.3),
    })
    firewall = Firewall(config)
    result = firewall.check(text, source="tool_output")
"""
from __future__ import annotations

from .config import CategoryPolicy, FirewallConfig, DEFAULT_CONFIG
from .core import CategoryScore, Firewall, FirewallResult, InjectionDetected
from .judge import JudgeVerdict

__all__ = [
    "Firewall",
    "FirewallConfig",
    "CategoryPolicy",
    "FirewallResult",
    "CategoryScore",
    "InjectionDetected",
    "JudgeVerdict",
    "check",
]

_default_firewall = Firewall(DEFAULT_CONFIG)


def check(text: str, context: str = "", source: str = "user_input") -> FirewallResult:
    """Check `text` against the default firewall configuration."""
    return _default_firewall.check(text, context=context, source=source)
