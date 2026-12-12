# Section A requirements

| Requirement | Implementation |
|---|---|
| Python 3.11 and MCP 2.x stdio | requirements.txt, app/servers, app/agents.py |
| Orchestrator and three tool-selecting agents | app/agents.py executes the model-selected tool for each evidence goal and validates the arguments and required output fields |
| JSON delegation, shared notes, ten-call cap, tool retry | app/agents.py |
| Exact SQLite schema and invoice text names, at least 500 rows and 30 documents | data/, app/seed.py |
| E01–E07 and adjusted payable | app/servers/ap_rules.py, app/agents.py |
| JSONL CLI outputs and per-case traces | app/run.py emits all six answer fields for every status, with null values for unavailable business fields |
| 20 labeled tests and five evaluation measures | data/cases.jsonl, app/evaluate.py, Makefile |
| Setup, environment variables and tested results | README.md, .env.example, PROGRESS.md |
