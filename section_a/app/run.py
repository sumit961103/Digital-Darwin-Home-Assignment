import argparse
import asyncio
import json
import re
from contextlib import AsyncExitStack
from pathlib import Path

from .agents import Abstain, Case, Clarify, connect


def records(path):
    with path.open(encoding="utf-8") as source:
        seen = set()
        for line in source:
            case = json.loads(line)
            case_id = case["case_id"]
            if not isinstance(case_id, str) or not re.fullmatch(r"[\w.-]+", case_id) or case_id in {".", ".."}:
                raise ValueError("Case IDs must be safe filenames.")
            if case_id in seen:
                raise ValueError(f"Duplicate case ID: {case_id}")
            seen.add(case_id)
            yield case


def serialize(result):
    # Preserve two decimal places in JSON while keeping the field numeric.
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
    return re.sub(r'("payable_amount_inr": )(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)',
                  lambda match: f"{match[1]}{float(match[2]):.2f}", encoded)


def unavailable_answer(note):
    return {
        "match_status": None, "exception_codes": None, "payable_amount_inr": None,
        "tax_type": None, "gstin_valid": None,
        "exception_note": " ".join(note.split()[:100]),
    }


async def run_case(record, trace, runtime, startup_error=None):
    case = Case(trace, runtime or ({}, {}, None))
    try:
        if startup_error:
            raise Abstain(startup_error)
        request = record.get("input")
        text = request.get("text") if isinstance(request, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise Clarify("Which invoice should I reconcile?")
        answer = await case.reconcile(text)
        status = "answered"
    except Clarify as exc:
        status, answer = "needs_clarification", unavailable_answer(str(exc))
    except Exception as exc:
        reason = str(exc) if isinstance(exc, Abstain) else f"Case processing failed ({type(exc).__name__})."
        status, answer = "abstained", unavailable_answer(reason)
        case.log("error", args={"reason": reason}, status=status)
    case.agent = "orchestrator"
    case.log("final", args={"llm_calls": case.calls}, status=status)
    return {"case_id": record["case_id"], "status": status,
            "final_answer": answer, "citations": case.citations}


async def run(input_path, output_path):
    # Validate all case IDs before creating or truncating artifacts.
    cases = list(records(input_path))
    traces = output_path / "traces"
    results_path = output_path / "results.jsonl"
    if input_path.resolve() == results_path.resolve() or any(
        input_path.resolve() == (traces / f"{case['case_id']}.jsonl").resolve() for case in cases
    ):
        raise ValueError("Input path conflicts with an output artifact.")
    traces.mkdir(parents=True, exist_ok=True)
    with results_path.open("w", encoding="utf-8") as output:
        async with AsyncExitStack() as stack:
            runtime, startup_error = None, None
            for _ in range(2):
                try:
                    runtime = await stack.enter_async_context(connect())
                    break
                except Exception as exc:
                    startup_error = f"MCP startup failed twice ({type(exc).__name__})."
            for record in cases:
                with (traces / f"{record['case_id']}.jsonl").open("w", encoding="utf-8") as trace:
                    trace.next_step = 1
                    result = await run_case(record, trace, runtime, startup_error if runtime is None else None)
                output.write(serialize(result) + "\n")
                output.flush()


def main():
    parser = argparse.ArgumentParser(description="Reconcile supplier invoices.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(run(args.input, args.output))


if __name__ == "__main__":
    main()
