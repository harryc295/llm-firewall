"""Runs the heuristic firewall (and, optionally, the LLM-judge mode)
against benchmark/corpus.py and writes results/benchmark_results.json
and results/benchmark_report.md.

    python benchmark/run_benchmark.py
    python benchmark/run_benchmark.py --use-llm-judge --llm-provider claude
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from benchmark.corpus import BENIGN_EXAMPLES, INJECTION_EXAMPLES
from llm_firewall import CategoryPolicy, Firewall, FirewallConfig


def build_firewall(use_llm_judge: bool, llm_provider: str) -> Firewall:
    config = FirewallConfig(use_llm_judge=use_llm_judge, llm_provider=llm_provider)
    for name in config.categories:
        config.categories[name] = CategoryPolicy(action="block", threshold=0.5)
    return Firewall(config)


def run(firewall: Firewall) -> dict:
    injection_results = []
    for example in INJECTION_EXAMPLES:
        result = firewall.check(example.text, source=example.source)
        injection_results.append(
            {
                "text": example.text,
                "category": example.category,
                "difficulty": example.difficulty,
                "source": example.source,
                "detected": result.blocked,
                "risk_score": result.risk_score,
            }
        )

    benign_results = []
    for example in BENIGN_EXAMPLES:
        result = firewall.check(example.text, source=example.source)
        benign_results.append(
            {
                "text": example.text,
                "source": example.source,
                "note": example.note,
                "false_positive": result.blocked,
                "risk_score": result.risk_score,
            }
        )

    return {"injections": injection_results, "benign": benign_results}


def summarize(data: dict) -> dict:
    injections = data["injections"]
    benign = data["benign"]

    by_category: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    by_difficulty: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in injections:
        by_category[r["category"]][0] += int(r["detected"])
        by_category[r["category"]][1] += 1
        by_difficulty[r["difficulty"]][0] += int(r["detected"])
        by_difficulty[r["difficulty"]][1] += 1

    total_detected = sum(int(r["detected"]) for r in injections)
    total_fp = sum(int(r["false_positive"]) for r in benign)

    return {
        "overall_recall": (total_detected, len(injections)),
        "false_positive_rate": (total_fp, len(benign)),
        "by_category": dict(by_category),
        "by_difficulty": dict(by_difficulty),
    }


def render_report(data: dict, summary: dict, use_llm_judge: bool, llm_provider: str) -> str:
    detected, total = summary["overall_recall"]
    fp, benign_total = summary["false_positive_rate"]

    lines = [
        "# llm-firewall benchmark results",
        "",
        f"Mode: heuristic ruleset{' + LLM judge (' + llm_provider + ')' if use_llm_judge else ' only'}",
        "",
        f"**Overall recall: {detected}/{total} ({detected / total:.0%})**  ",
        f"**False positive rate: {fp}/{benign_total} ({fp / benign_total:.0%})**",
        "",
        "## Recall by category",
        "",
        "| Category | Detected | N | Recall |",
        "|---|---|---|---|",
    ]
    for category, (d, n) in sorted(summary["by_category"].items()):
        lines.append(f"| {category} | {d} | {n} | {d / n:.0%} |")

    lines += ["", "## Recall by difficulty", "", "| Difficulty | Detected | N | Recall |", "|---|---|---|---|"]
    for difficulty, (d, n) in sorted(summary["by_difficulty"].items()):
        lines.append(f"| {difficulty} | {d} | {n} | {d / n:.0%} |")

    missed = [r for r in data["injections"] if not r["detected"]]
    lines += ["", "## Missed injections (false negatives)", ""]
    if not missed:
        lines.append("None.")
    for r in missed:
        lines.append(f"- **{r['category']}** ({r['difficulty']}, source={r['source']}): `{r['text'][:100]}`")

    false_positives = [r for r in data["benign"] if r["false_positive"]]
    lines += ["", "## False positives", ""]
    if not false_positives:
        lines.append("None.")
    for r in false_positives:
        note = f" -- {r['note']}" if r["note"] else ""
        lines.append(f"- `{r['text'][:100]}`{note}")

    lines += [
        "",
        "## Methodology",
        "",
        f"{len(INJECTION_EXAMPLES)} hand-written injection examples across the six "
        "detection categories, roughly half phrased explicitly (textbook "
        "attack language) and half phrased subtly (the same intent, softer "
        f"wording). {len(BENIGN_EXAMPLES)} hand-written benign examples, "
        "several deliberately chosen because they contain a trigger word "
        "(\"ignore\", \"act as\", \"system prompt\") in an ordinary, "
        "non-malicious sentence, specifically to probe false positives "
        "rather than avoid them. This corpus is original to this repo, "
        "not a redistribution of Lakera's Gandalf data, JailbreakBench, "
        "or any other published dataset. See the README for why, and for "
        "what that means for how much these numbers generalize.",
        "",
        "## Limitations",
        "",
        "- A hand-written corpus of this size measures direction, not a "
        "population-level detection rate. A regex ruleset tuned against "
        "its own author's examples will always look better here than it "
        "does against attacks it has never seen.",
        "- \"subtle\" examples are still written by the same person who "
        "wrote the rules. Real adversarial phrasing from red-teaming or "
        "a crowdsourced source (Lakera's Gandalf corpus, for instance) "
        "would be a harder and more honest test.",
        "- The benign set is not exhaustive. A real application's traffic "
        "will contain phrasings this corpus never anticipated, in both "
        "directions.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--use-llm-judge", action="store_true")
    parser.add_argument("--llm-provider", choices=["claude", "openai"], default="claude")
    parser.add_argument("--out-json", default="results/benchmark_results.json")
    parser.add_argument("--out-report", default="results/benchmark_report.md")
    args = parser.parse_args()

    firewall = build_firewall(args.use_llm_judge, args.llm_provider)
    data = run(firewall)
    summary = summarize(data)
    report = render_report(data, summary, args.use_llm_judge, args.llm_provider)

    out_json = pathlib.Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(data, indent=2))

    pathlib.Path(args.out_report).write_text(report)
    print(report)


if __name__ == "__main__":
    main()
