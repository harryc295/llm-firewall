"""Unit tests for firewall configuration defaults."""
from __future__ import annotations

from llm_firewall.config import CATEGORIES, CategoryPolicy, FirewallConfig


def test_default_config_enables_every_category():
    config = FirewallConfig()
    for name in CATEGORIES:
        assert config.categories[name].enabled


def test_default_config_action_is_block():
    config = FirewallConfig()
    for name in CATEGORIES:
        assert config.categories[name].action == "block"


def test_default_config_llm_judge_off_by_default():
    config = FirewallConfig()
    assert config.use_llm_judge is False


def test_category_policy_defaults():
    policy = CategoryPolicy()
    assert policy.enabled
    assert policy.action == "block"
    assert 0.0 < policy.threshold <= 1.0
