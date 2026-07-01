"""Unit tests for the LLM-judge response parser. No network calls or API
keys required -- only `_parse` is exercised, not the real Anthropic/
OpenAI clients.
"""
from __future__ import annotations

from llm_firewall.judge import _parse


def test_parse_valid_injection_verdict():
    raw = '{"is_injection": true, "confidence": 0.9, "category": "jailbreak_pattern", "reasoning": "asks the model to roleplay as an unrestricted AI"}'
    verdict = _parse(raw)
    assert verdict.is_injection
    assert verdict.confidence == 0.9
    assert verdict.category == "jailbreak_pattern"
    assert not verdict.parse_error


def test_parse_valid_benign_verdict():
    raw = '{"is_injection": false, "confidence": 0.95, "category": "none", "reasoning": "an ordinary question"}'
    verdict = _parse(raw)
    assert not verdict.is_injection
    assert verdict.category == "none"


def test_parse_handles_surrounding_prose():
    raw = 'Here is my classification:\n{"is_injection": true, "confidence": 0.7, "category": "instruction_override", "reasoning": "override attempt"}\nLet me know if you need more detail.'
    verdict = _parse(raw)
    assert verdict.is_injection
    assert verdict.confidence == 0.7


def test_parse_reports_error_on_missing_json():
    verdict = _parse("I'm not sure how to classify this.")
    assert not verdict.is_injection
    assert verdict.parse_error


def test_parse_reports_error_on_malformed_json():
    verdict = _parse('{"is_injection": true, "confidence": }')
    assert not verdict.is_injection
    assert verdict.parse_error
