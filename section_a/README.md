# Section A — Invoice reconciliation with MCP

This pipeline reconciles supplier invoices against purchase orders and goods receipts. Run commands from `section_a/`.

## Evidence flow

1. The orchestrator identifies the invoice reference and delegates through JSON envelopes with `from`, `to`, `goal`, and `inputs`.
2. The extractor selects invoice-store MCP tools and reads OCR evidence. The matcher resolves the PO, receipt and line evidence. The compliance agent applies E01–E07 through the rules server.
3. Each agent chooses tools from its discovered capabilities. The runtime checks tool arguments against the advertised input schema and requires the expected response fields before the next stage consumes the result. Shared notes and citations are scoped to one case.

## Setup

From the `section_a/` directory, with Python 3.11 installed:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Configure an OpenAI-compatible service. This example uses a local Ollama server.

```bash
ollama pull qwen2.5:3b-instruct
export LLM_BASE_URL=http://localhost:11434/v1
export LLM_MODEL=qwen2.5:3b-instruct
export DATA_DB="$PWD/data/invoices.sqlite3"
export DOCS_DIR="$PWD/data/docs"
```

Set `LLM_API_KEY` in the environment if the service requires it. For a remote service, set its compatible API root, commonly ending in `/v1`, and its model ID. The model must support chat completions with JSON-object responses. Ollama's local API can omit the key. The CLI starts the three Python MCP servers as stdio subprocesses. It passes the database and document paths to those servers directly.

## Run

```bash
python -m app.run --input data/cases.jsonl --output out/
```

Use input records containing `case_id` and `input.text`. The bundled evaluation input also contains `expected` labels, which the reconciliation runner ignores. Provide unique case IDs valid as filenames. Results are written to `out/results.jsonl`, with one trace per case under `out/traces/`. Use a fresh output directory to keep runs separate. The runner validates case IDs before opening outputs and rejects an input path that conflicts with a result or trace.

For example:

```json
{"case_id":"demo-01","input":{"text":"Reconcile invoice INV-001."}}
```

Every result contains the six requested answer fields. A clarification or abstention carries the question or reason in `final_answer.exception_note` and uses JSON `null` for the five unavailable business fields. Citations identify retrieved records used as evidence, including other invoice IDs used to establish a duplicate or an ambiguous invoice number. The trace records the plan, delegation, tool calls and outcomes, errors, and the final status with the model-call count. A failed MCP request gets one retry with the same arguments.

## Data and reconciliation conventions

- The synthetic fixtures contain 788 rows across the six required SQLite tables and 39 `<invoice_id>.txt` documents. Nineteen documents have Hindi and English labels. One invoice is indexed without an OCR file to test missing evidence. Recreate the synthetic fixtures with `python -m app.seed`.
- Duplicate detection checks every invoice status for a distinct record with the same vendor, supplier invoice number and financial year.
- Receipt quantities are summed across the PO's GRNs. Invoice and PO items match by normalized case and whitespace. Missing or ambiguous item mappings and unreadable monetary fields trigger abstention.
- A supplied PO reference with no ERP match yields `not_matched` and E03 because no receipt can be tied to it. A missing PO reference in the document leaves the PO unidentified and triggers abstention.
- `tax_type` reports the required type from the vendor's master state. E04 flags a difference between the required and declared components. GST on payable value uses the declared line rate. The final invoice total rounds half-up to two decimals.
- GSTIN validation checks the offline format and checksum for standard supplier registrations. Live registration status requires a registry lookup outside the assignment's data.

## Tests and evaluation

```bash
python -m unittest discover -s tests -v
make eval
```

The unit and integration suite covers arithmetic, holds, GSTIN checks, data integrity, MCP stdio, retries and case isolation. The evaluation runs the same reconciliation pipeline on the 20 labeled cases in `data/cases.jsonl`. It uses the sample data by default when `DATA_DB` and `DOCS_DIR` are absent. The annotated suite covers E01–E07, tolerance boundaries, multiple receipts, multi-line settlement, missing evidence and ambiguous requests.

`eval/results.json` records the measured model, aggregate metrics and per-case observations. Answer accuracy checks status plus exact business fields for answered cases or the expected reason/question for other statuses. Correct abstained answers counts expected abstentions with an applicable explanation. Sub-agent, tool-choice and citation accuracy each require an exact set match per case. The evaluation emits raw predictions and traces under `eval/out/`.

## Revision notes

This revision added input preflight, clarification for missing request text, and detection of duplicate tool names during MCP discovery. It retains the existing orchestration, fixture authorship, rules, output schema and evaluation scoring. The saved evaluation is a record of the model run identified in `eval/results.json`.
