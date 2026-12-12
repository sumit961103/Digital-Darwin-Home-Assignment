"""Run the ordinary CLI pipeline against the labeled Section A cases."""
import asyncio
import json
import os
from pathlib import Path

from .run import run

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
EVAL = ROOT / "eval"


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def score_case(expected, result, trace):
    status = result["status"]
    answer = result["final_answer"]
    agents = {step["args"]["to"] for step in trace if step["event"] == "delegate"}
    tool_choices = {step["tool"] for step in trace if step["event"] == "tool_call"}
    citation_ids = set(result["citations"])
    answer_correct = status == expected["status"]
    if status == "answered" and answer_correct:
        answer_correct = all(answer.get(key) == value for key, value in expected["answer"].items())
        note = answer.get("exception_note", "")
        answer_correct &= 0 < len(note.split()) <= 100
    elif answer_correct:
        note = answer.get("exception_note", "").lower()
        answer_correct = 0 < len(note.split()) <= 100 and any(
            term.lower() in note for term in expected["reason_terms"]
        )
        if status == "needs_clarification":
            answer_correct &= "?" in note
    return {
        "case_id": result["case_id"], "answer_correct": answer_correct,
        "correct_abstention": expected["status"] == "abstained" and answer_correct,
        "sub_agents_correct": agents == set(expected["agents"]),
        "tool_choice_correct": tool_choices == set(expected["tools"]),
        "citations_correct": citation_ids == set(expected["citations"]),
        "actual": result, "agents": sorted(agents), "tools": sorted(tool_choices),
    }


def main():
    if not all(os.environ.get(key, "").strip() for key in ("LLM_BASE_URL", "LLM_MODEL")):
        raise SystemExit("Set LLM_BASE_URL and LLM_MODEL before running make eval.")
    os.environ.setdefault("DATA_DB", str(DATA / "invoices.sqlite3"))
    os.environ.setdefault("DOCS_DIR", str(DATA / "docs"))
    cases = DATA / "cases.jsonl"
    output = EVAL / "out"
    asyncio.run(run(cases, output))
    expected = {case["case_id"]: case["expected"] for case in read_jsonl(cases)}
    results = read_jsonl(output / "results.jsonl")
    scores = [
        score_case(expected[row["case_id"]], row, read_jsonl(output / "traces" / f"{row['case_id']}.jsonl"))
        for row in results
    ]
    count = len(expected)
    abstention_cases = sum(item["status"] == "abstained" for item in expected.values())
    report = {
        "model": os.environ.get("LLM_MODEL"), "case_count": count,
        "answer_accuracy": sum(row["answer_correct"] for row in scores) / count,
        "correct_abstained_answers": sum(row["correct_abstention"] for row in scores),
        "expected_abstained_answers": abstention_cases,
        "sub_agent_accuracy": sum(row["sub_agents_correct"] for row in scores) / count,
        "tool_choice_accuracy": sum(row["tool_choice_correct"] for row in scores) / count,
        "citation_accuracy": sum(row["citations_correct"] for row in scores) / count,
        "cases": scores,
    }
    (EVAL / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "cases"}, indent=2))


if __name__ == "__main__":
    main()
