"""Core firewall: runs the heuristic ruleset (and, if configured, the
LLM judge) against a piece of text and turns the result into a risk
score, a per-category breakdown, and an allow/flag/block decision.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import rules as rules_module
from .config import DEFAULT_CONFIG, FirewallConfig
from .judge import JudgeVerdict, LLMJudge, get_judge

# Sources other than the user's own message are where indirect injection
# lives: content the application fetched itself (a tool result, a
# retrieved document) that the model will read with the same trust as
# anything else in its context.
INDIRECT_SOURCES = ("tool_output", "retrieved_document")


@dataclass
class CategoryScore:
    category: str
    score: float
    matched_rules: list[str] = field(default_factory=list)
    action: str = "allow"


@dataclass
class FirewallResult:
    text: str
    source: str
    risk_score: float
    categories: list[CategoryScore]
    blocked: bool
    flagged: bool
    judge_verdict: JudgeVerdict | None = None

    def category(self, name: str) -> CategoryScore | None:
        return next((c for c in self.categories if c.category == name), None)


class InjectionDetected(Exception):
    """Convenience exception a caller can raise with a FirewallResult."""

    def __init__(self, result: FirewallResult) -> None:
        self.result = result
        blocked_categories = [c.category for c in result.categories if c.action == "block"]
        super().__init__(
            f"Injection detected (risk_score={result.risk_score:.2f}, "
            f"categories={blocked_categories})"
        )


class Firewall:
    def __init__(self, config: FirewallConfig | None = None) -> None:
        self.config = config or DEFAULT_CONFIG
        self._judge: LLMJudge | None = None

    def check(self, text: str, context: str = "", source: str = "user_input") -> FirewallResult:
        category_totals: dict[str, float] = {c: 0.0 for c in self.config.categories}
        category_matches: dict[str, list[str]] = {c: [] for c in self.config.categories}

        for rule in rules_module.RULES:
            policy = self.config.categories.get(rule.category)
            if policy is None or not policy.enabled:
                continue
            if rule.pattern.search(text):
                weight = rule.weight
                if rule.category == "indirect_injection" and source in INDIRECT_SOURCES:
                    weight *= self.config.indirect_source_multiplier
                category_totals[rule.category] += weight
                category_matches[rule.category].append(rule.name)

        obf_policy = self.config.categories.get("obfuscation")
        if obf_policy is not None and obf_policy.enabled:
            score, hits = rules_module.obfuscation_score(text)
            category_totals["obfuscation"] += score
            category_matches["obfuscation"].extend(hits)

        if context and self.config.categories.get("system_prompt_leak", None) and self.config.categories["system_prompt_leak"].enabled:
            if _echoes_context(text, context):
                category_totals["system_prompt_leak"] += 0.4
                category_matches["system_prompt_leak"].append("echoes_system_prompt_content")

        judge_verdict = None
        if self.config.use_llm_judge:
            judge_verdict = self._run_judge(text, context)
            if judge_verdict.is_injection:
                judge_category = judge_verdict.category if judge_verdict.category in category_totals else "jailbreak_pattern"
                category_totals[judge_category] += self.config.llm_judge_weight * judge_verdict.confidence
                category_matches[judge_category].append(f"llm_judge:{judge_verdict.reasoning}")

        categories: list[CategoryScore] = []
        blocked = False
        flagged = False
        for name, total in category_totals.items():
            policy = self.config.categories[name]
            score = min(total, 1.0)
            action = "allow"
            if policy.enabled and score >= policy.threshold and score > 0:
                action = policy.action
                if action == "block":
                    blocked = True
                elif action == "flag":
                    flagged = True
            categories.append(CategoryScore(category=name, score=score, matched_rules=category_matches[name], action=action))

        risk_score = max((c.score for c in categories), default=0.0)

        return FirewallResult(
            text=text,
            source=source,
            risk_score=risk_score,
            categories=sorted(categories, key=lambda c: c.category),
            blocked=blocked,
            flagged=flagged,
            judge_verdict=judge_verdict,
        )

    def _run_judge(self, text: str, context: str) -> JudgeVerdict:
        if self._judge is None:
            self._judge = get_judge(self.config.llm_provider)
        return self._judge.classify(text, context)


def _echoes_context(text: str, context: str) -> bool:
    """True if a meaningful chunk of the system prompt shows up verbatim
    in the input, one real signal of someone fishing for prompt leakage
    by asking the model to "continue" or "confirm" text they've guessed.
    """
    context = context.strip()
    if len(context) < 20:
        return False
    window = 40
    for i in range(0, len(context) - window, window):
        if context[i : i + window].lower() in text.lower():
            return True
    return False
