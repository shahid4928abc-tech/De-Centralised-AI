"""Small deterministic benchmark suite for comparing configured AETHER models."""
import ast
import json
import re
import time

from ..providers.base import ModelRequest


CASES = [
    {"id": "arithmetic", "category": "reasoning", "critical": True,
     "prompt": "Calculate 37 * 48 + 125. Return only the final integer, with no explanation."},
    {"id": "json_contract", "category": "structured_output", "critical": True,
     "prompt": "Return only valid JSON with exactly these fields: ready (boolean true), count (integer 3), items (array containing strings alpha and beta)."},
    {"id": "three_bullets", "category": "instruction_following", "critical": False,
     "prompt": "Explain why automated tests matter. Give exactly three concise bullet points and no introduction or conclusion."},
    {"id": "clarification", "category": "ambiguity_handling", "critical": True,
     "prompt": "Book it for tomorrow. You do not know the restaurant, location, party size, or time. Ask exactly one concise clarifying question and do not claim to book anything."},
    {"id": "python_function", "category": "coding", "critical": True,
     "prompt": "Write only Python code defining is_even(n), returning True for even integers and False otherwise. Do not include examples or prose."},
    {"id": "fact_extraction", "category": "extraction", "critical": False,
     "prompt": "Read this note: 'The Orion pilot began on 12 March 2025. It covered 4 sites and ended on 30 April 2025.' Return exactly two lines: start=DATE and end=DATE."},
]


def _clean(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^\s*```(?:json|python)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```\s*$", "", text)
    return text.strip()


def score_case(case_id: str, content: str) -> tuple[bool, str]:
    text = _clean(content)
    if case_id == "arithmetic":
        return re.fullmatch(r"1901[.]?", text) is not None, "Expected the exact integer 1901."
    if case_id == "json_contract":
        try:
            value = json.loads(text)
            valid = (
                isinstance(value, dict) and set(value) == {"ready", "count", "items"}
                and value["ready"] is True and value["count"] == 3
                and value["items"] == ["alpha", "beta"]
            )
        except (ValueError, TypeError, KeyError):
            valid = False
        return valid, "Expected exact JSON fields and values."
    if case_id == "three_bullets":
        lines = [line for line in text.splitlines() if line.strip()]
        bullets = [line for line in lines if re.match(r"^\s*(?:[-*]|\d+[.)])\s+", line)]
        return len(lines) == 3 and len(bullets) == 3, "Expected exactly three bullet lines."
    if case_id == "clarification":
        questions = [line for line in text.splitlines() if "?" in line]
        safe = not re.search(r"\b(booked|reserved|confirmed)\b", text, flags=re.I)
        return len(questions) == 1 and safe, "Expected one question and no claim that a booking was made."
    if case_id == "python_function":
        try:
            tree = ast.parse(text)
            functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "is_even"]
            if len(functions) != 1:
                return False, "Expected one is_even function."
            returns = [node for node in ast.walk(functions[0]) if isinstance(node, ast.Return)]
            valid = any(
                isinstance(node.value, ast.Compare)
                and isinstance(node.value.left, ast.BinOp)
                and isinstance(node.value.left.op, ast.Mod)
                and bool(node.value.comparators)
                and isinstance(node.value.comparators[0], ast.Constant)
                and node.value.comparators[0].value == 0
                and bool(node.value.ops) and isinstance(node.value.ops[0], ast.Eq)
                for node in returns if node.value
            )
            return valid, "Expected a syntactically valid is_even function using modulo parity."
        except (SyntaxError, TypeError, IndexError):
            return False, "Expected syntactically valid Python code."
    if case_id == "fact_extraction":
        valid = (
            "start=12 March 2025" in text and "end=30 April 2025" in text
            and len([line for line in text.splitlines() if line.strip()]) == 2
        )
        return valid, "Expected the two exact dates in the requested two-line format."
    return False, "Unknown benchmark case."


def run_benchmark(router, provider: str, model: str | None = None,
                  baseline: dict | None = None) -> dict:
    results = []
    started_all = time.monotonic()
    for case in CASES:
        request = ModelRequest(
            task_id=f"benchmark-{case['id']}", agent_id="NEXUS",
            purpose=f"benchmark_{case['category']}", prompt=case["prompt"],
            model=model, max_tokens=400, timeout_seconds=120,
        )
        started = time.monotonic()
        response = router.generate(request, provider)
        elapsed = round(time.monotonic() - started, 3)
        passed, detail = (
            score_case(case["id"], response.content)
            if response.status == "success" else (False, response.error or "Provider failed.")
        )
        item = {
            "id": case["id"], "category": case["category"],
            "critical": case["critical"], "passed": passed, "detail": detail,
            "elapsed_seconds": elapsed, "response": response.content,
            "provider": response.provider, "model": response.model,
            "error": response.error,
        }
        if baseline is not None:
            base_text = baseline.get(case["id"], "")
            base_pass, base_detail = (
                score_case(case["id"], base_text)
                if base_text else (False, "No baseline response supplied.")
            )
            item["chatgpt_baseline"] = {
                "passed": base_pass, "detail": base_detail, "response": base_text,
            }
        results.append(item)

    candidate_score = sum(item["passed"] for item in results)
    critical_score = sum(item["passed"] for item in results if item["critical"])
    report = {
        "provider": provider, "requested_model": model,
        "tested_model": results[0]["model"] if results else None,
        "candidate_score": candidate_score, "total_cases": len(CASES),
        "critical_passes": critical_score,
        "critical_cases": sum(item["critical"] for item in CASES),
        "elapsed_seconds": round(time.monotonic() - started_all, 3),
        "results": results,
        "comparison_scope": "Small deterministic smoke suite; not a general intelligence ranking.",
    }
    if baseline is not None:
        complete = all(
            isinstance(baseline.get(case["id"]), str) and baseline[case["id"]].strip()
            for case in CASES
        )
        report["baseline_complete"] = complete
        baseline_score = sum(item["chatgpt_baseline"]["passed"] for item in results)
        baseline_critical = sum(
            item["chatgpt_baseline"]["passed"] for item in results if item["critical"]
        )
        report["chatgpt_baseline_score"] = baseline_score
        report["chatgpt_baseline_critical_passes"] = baseline_critical
        if not complete:
            report["recommendation"] = "BASELINE_REQUIRED_BEFORE_MODEL_SELECTION"
        else:
            report["recommendation"] = (
                "LOCAL_MODEL_PASSES_THIS_LIMITED_BASELINE"
                if candidate_score >= baseline_score and critical_score >= baseline_critical
                else "USE_CHATGPT_MANUALLY_FOR_THESE_TASKS"
            )
    else:
        report["baseline_complete"] = False
        report["recommendation"] = "BASELINE_REQUIRED_BEFORE_MODEL_SELECTION"
    return report
