# Section A progress

## Phase 1 — Requirements

Read the assignment and mapped Section A in REQUIREMENTS.md and PLAN.md.

## Phase 2 — Data and MCP

Generated synthetic SQLite and OCR fixtures. Implemented the three stdio MCP servers and ten tools.

## Phase 3 — Reconciliation

Implemented the orchestrator, delegated agents, structured model responses, shared case notes, tool retries, case traces and JSONL CLI. Verified 14 unit and integration checks under Python 3.11.17.

## Phase 4 — Evaluation

The post-audit `make eval` run with `qwen2.5:3b-instruct` measured 100% answer accuracy, 100% sub-agent accuracy, 100% tool-choice accuracy, and 100% citation accuracy. 2 of 2 expected abstentions were correct. Verified all 20 predictions and traces, the six answer fields for each status, the numeric output format and the ten-call cap. See eval/results.json for per-case results.

The bundled synthetic cases and the tested Ollama model define the measured coverage. Evaluator-provided data and models remain unverified. Section B is the next assignment phase.

| Phase | Files | Verification command |
|---|---|---|
| Requirements | REQUIREMENTS.md, PLAN.md | Review against the supplied assignment |
| Data and MCP | data/invoices.sqlite3, data/docs/, app/seed.py, app/servers/ | `python -m app.seed` reproduces the 788 rows and 39 OCR files |
| Reconciliation | app/agents.py, app/run.py, tests/test_section_a.py | `python -m unittest discover -s tests -v` |
| Evaluation | data/cases.jsonl, app/evaluate.py, Makefile | `make eval` |

## Post-audit changes

Model-selected tools now drive MCP dispatch. Added regression checks for selection, schema validation, missing evidence, and clarification output shape. Unavailable answer fields use JSON null.
