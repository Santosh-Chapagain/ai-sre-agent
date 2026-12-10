"""Small helpers shared by every evaluation (retriever now, agent on Day 6)."""

import json
from pathlib import Path


def load_goldens(path) -> list[dict]:
    """Read the golden set: the fixed, human-written truth (a JSON list)."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def summarize_by_metric(result) -> dict:
    """DeepEval's result -> {metric name: {"average": score, "passed": "17/20"}}."""
    scores, passed = {}, {}
    for test in result.test_results:
        for metric in test.metrics_data:
            scores.setdefault(metric.name, []).append(metric.score or 0.0)
            passed[metric.name] = passed.get(metric.name, 0) + (1 if metric.success else 0)
    return {
        name: {"average": round(sum(values) / len(values), 3), "passed": f"{passed[name]}/{len(values)}"}
        for name, values in scores.items()
    }


def print_summary(name: str, summary: dict) -> None:
    print(f"\n=== {name} evaluation ===")
    for metric, numbers in summary.items():
        print(f"{metric:28} average {numbers['average']:.3f}   passed {numbers['passed']}")
