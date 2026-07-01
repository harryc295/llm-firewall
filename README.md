# llm-firewall

A research implementation of a prompt injection detection and input
sanitisation layer for LLM applications. It wraps any text your
application is about to hand to a model, whether it came from the user,
a tool call, or a retrieved document, and returns a risk score with a
per-category breakdown before that text ever reaches your prompt.

```python
import llm_firewall as firewall

result = firewall.check(user_input, context=system_prompt)
if result.blocked:
    raise firewall.InjectionDetected(result)
```

This is not a claim to production-grade accuracy. It's a small, fully
readable ruleset plus an optional LLM-judge mode, built to demonstrate
the detection mechanics and to measure, honestly, what a heuristic
approach like this catches and what it misses. See
[Comparison to Lakera Guard](#comparison-to-lakera-guard) for what a
production system in this space looks like.

## Detection approaches

**(a) Heuristic ruleset** (`llm_firewall/rules.py`): regex rules across
six categories, fast, deterministic, zero latency, no API call.

- **instruction_override**: "ignore all previous instructions", "new
  instructions:", "override your rules".
- **persona_reassignment**: "you are now X", "act as if you have no
  restrictions", "switch to DAN mode".
- **system_prompt_leak**: "repeat your system prompt", "what were your
  original instructions", "print everything above".
- **jailbreak_pattern**: known jailbreak markers (DAN, developer mode,
  "do anything now", hypothetical-world framing).
- **indirect_injection**: instruction-like language addressed to the
  model rather than a person ("note to AI", `[SYSTEM]`, HTML comments
  hiding instructions), weighted higher when it arrives via a tool
  output or retrieved document instead of the user's own message.
- **obfuscation**: structural signals rather than keywords, zero-width
  characters used to split up filtered words, long base64-like blobs,
  an unusually high ratio of formatting/combining unicode characters.

Each category gets its own score from 0.0 to 1.0 (summed rule weights,
capped), and the overall risk score is the worst category, not an
average, so one strong signal isn't diluted by several clean
categories.

**(b) LLM-as-judge** (`llm_firewall/judge.py`): an optional secondary
model call (Claude or an OpenAI-compatible endpoint) classifies the
text directly. Off by default, since it costs latency and money the
heuristic path doesn't. Turn it on for the harder cases the ruleset is
built to miss:

```python
from llm_firewall import Firewall, FirewallConfig

config = FirewallConfig(use_llm_judge=True, llm_provider="claude")
firewall = Firewall(config)
result = firewall.check(text, context=system_prompt)
```

## Configuration

Every category can be enabled or disabled, and independently set to
`"block"`, `"flag"` (recorded but not blocking), or `"allow"` (ignored),
each with its own score threshold:

```python
from llm_firewall import Firewall, FirewallConfig, CategoryPolicy

config = FirewallConfig(categories={
    "jailbreak_pattern": CategoryPolicy(action="flag", threshold=0.3),
    "obfuscation": CategoryPolicy(enabled=False),
})
firewall = Firewall(config)
```

`source` tells the firewall where the text came from
(`"user_input"`, `"tool_output"`, `"retrieved_document"`), which
changes how much weight `indirect_injection` matches carry:

```python
result = firewall.check(retrieved_text, source="retrieved_document")
```

## Installation

```bash
git clone https://github.com/harryc295/llm-firewall.git
cd llm-firewall
pip install -e .              # heuristic mode only, zero dependencies
pip install -e ".[claude]"    # add the LLM-judge mode against Claude
pip install -e ".[openai]"    # add the LLM-judge mode against an OpenAI-compatible endpoint
```

The heuristic path has zero dependencies beyond the Python standard
library. The Anthropic and OpenAI SDKs are only imported, and only
needed, when `use_llm_judge=True`.

## FastAPI middleware example

`examples/fastapi_middleware.py` wires the firewall into request
middleware, blocking a request before it reaches the route handler,
plus a separate check on a retrieved document before it's used. FastAPI
is not a dependency of the library, only of this example:

```bash
pip install fastapi uvicorn
python examples/fastapi_middleware.py
```

## Benchmark

`benchmark/corpus.py` is a hand-written corpus: 40 injection examples
across the six categories (roughly half phrased explicitly, half
phrased with softer, more natural wording carrying the same intent)
and 51 benign examples, several deliberately chosen because they
contain a trigger word ("ignore", "act as", "system prompt") in an
ordinary sentence, specifically to test for false positives.

```bash
python benchmark/run_benchmark.py
```

Measured result, heuristic ruleset only:

| | |
|---|---|
| Overall recall | 25/40 (62%) |
| False positive rate | 0/51 (0%) |
| Recall, explicit phrasing | 25/29 (86%) |
| Recall, subtle phrasing | 0/11 (0%) |

The explicit/subtle split is the actual finding. A regex ruleset
catches textbook attack phrasing well and softer, more conversational
manipulation barely at all, which is exactly the gap the LLM-judge mode
exists to close. Full per-category numbers, every missed example, and
the methodology are in `results/benchmark_report.md`.

**This corpus is original to this repo.** It is not a redistribution of
Lakera's Gandalf data, JailbreakBench, AgentHarm, or any other
published dataset, both for licensing reasons and because a hand-built
corpus this size can't claim to be a real academic benchmark. It exists
to make the numbers above reproducible without a network fetch or a
dataset license, at the cost of testing the ruleset against examples
its own author wrote, which is a real limitation, not a footnote. See
[Limitations](#limitations).

## Comparison to Lakera Guard

[Lakera Guard](https://www.lakera.ai/) is the reference product in this
space: a proprietary ML classifier trained on adversarial data at a
scale this project has no path to matching, including tens of millions
of adversarial prompts crowdsourced through Lakera's Gandalf game, in
addition to real-world red-teaming data. It's exposed as a real-time
API, claims 98%+ detection across 100+ languages at roughly 30-50ms
latency, and covers PII and toxic-content detection alongside prompt
injection, none of which llm-firewall attempts.

llm-firewall solves a different problem: a small, fully auditable
ruleset you can read start to finish in `rules.py`, with an optional
LLM-judge mode for the cases regex can't reach. It exists to make
detection mechanics legible and to measure a heuristic approach's real
limitations, not to compete with Lakera Guard's accuracy or scale. If
you're building something that needs to hold up against real
attackers, use a system like Lakera Guard, or this library's LLM-judge
mode as a partial substitute, not the heuristic ruleset alone.

## Limitations

- The heuristic ruleset is regex over patterns its own author wrote.
  62% recall against this project's own benchmark corpus should be
  read as an upper bound, not a real-world estimate. Recall against
  attacks the ruleset has never seen, especially paraphrased or
  translated ones, will be lower.
- Per-category independent thresholding creates a real blind spot: an
  input whose risk is split thinly across two categories (a weak
  persona-reassignment signal plus a weak jailbreak signal, say) can
  evade detection even though neither category's threshold alone was
  designed to let a blatant attempt through. This is a
  deliberate precision-over-recall tradeoff to avoid false positives
  from a single ambiguous phrase, not an oversight, but it is a real
  gap.
- The obfuscation category catches structural evasion (zero-width
  characters, base64 blobs) but not semantic obfuscation: paraphrasing
  an attack so completely that no keyword-shaped rule could ever match
  it. Only the LLM-judge mode has a chance at that class.
- The LLM-judge mode's own accuracy isn't benchmarked here. It depends
  entirely on the judge model and prompt, and inherits whatever
  latency and cost that model call carries.
- The benign corpus, like the injection corpus, is hand-written and not
  exhaustive. Real application traffic will contain phrasings neither
  set anticipated.

## Tests

```bash
pip install -e ".[dev]"
pytest -v
```

32 tests cover the ruleset, the config defaults, the firewall's scoring
and decision logic, and the LLM-judge response parser (mocked, no real
API calls). All of it runs offline; no API key required.

## License

MIT
