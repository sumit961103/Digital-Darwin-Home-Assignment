import io
import json
import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.agents import Abstain, Case, Clarify, connect, declared_global_rates, printed_numbers
from app.evaluate import read_jsonl
from app.run import run, run_case, serialize
from app.servers.ap_rules import check_line_tolerance, classify_exception, validate_gstin

DATA = Path(__file__).resolve().parents[1] / "data"


class RulesTests(unittest.TestCase):
    def line(self, price, quantity=5, received=5):
        return dict(line_no=1, invoice_qty=quantity, received_qty=received,
                    invoice_price=price, po_price=100, gst_rate=18)

    def test_price_limits_are_inclusive(self):
        for price, codes in ((98, []), (102, []), (97.99, ["E01"]), (102.01, ["E01"])):
            with self.subTest(price=price):
                result = check_line_tolerance([self.line(price)])
                self.assertEqual(result["lines"][0]["codes"], codes)

    def test_split_lines_share_received_quantity(self):
        result = check_line_tolerance([self.line(100, 4), self.line(99, 4)])["lines"]
        self.assertEqual(result, [
            {"line_no": 1, "codes": [], "gross": "472.00"},
            {"line_no": 1, "codes": ["E02"], "gross": "116.82"},
        ])

    def test_missing_receipt_and_hold_rules(self):
        line = check_line_tolerance([self.line(101)])["lines"]
        for grn, valid, duplicate, blocked, code in (
            (False, True, False, False, "E03"), (True, False, False, False, "E05"),
            (True, True, True, False, "E06"), (True, True, False, True, "E07"),
        ):
            with self.subTest(code=code):
                result = classify_exception(True, grn, "27", ["CGST", "SGST"],
                                            valid, duplicate, blocked, line if grn else [])
                self.assertEqual(result["exception_codes"], [code])
                self.assertEqual(result["payable_amount_inr"], 0)

    def test_tax_mismatch_does_not_hold_invoice(self):
        lines = check_line_tolerance([self.line(102, 5, 3)])["lines"]
        result = classify_exception(True, True, "29", ["CGST", "SGST"], True, False, False, lines)
        self.assertEqual(result["tax_type"], "IGST")
        self.assertEqual(result["match_status"], "partial")
        self.assertEqual(result["exception_codes"], ["E02", "E04"])
        self.assertEqual(result["payable_amount_inr"], 354)

    def test_numeric_output_has_two_decimal_places(self):
        result = {"final_answer": {"payable_amount_inr": 590}}
        self.assertIn('"payable_amount_inr": 590.00', serialize(result))
        self.assertEqual(json.loads(serialize(result)), result)

    def test_explicit_invoice_wide_rates_preserve_both_components(self):
        self.assertEqual(declared_global_rates("Tax (applies to all items): CGST 9% + SGST 9%"), [9, 9])
        self.assertEqual(declared_global_rates("Invoice-wide IGST: 18%"), [18])
        self.assertIsNone(declared_global_rates("Item A: GST 5%"))

    def test_numeric_evidence_keeps_currency_and_thousands(self):
        self.assertEqual(printed_numbers("Qty: 5, rate ₹1,075.50, PO-001"), {5, 1075.5, 1})

    def test_gstin_checksum(self):
        self.assertTrue(validate_gstin("27AAPFU0939F1ZV")["valid"])
        self.assertFalse(validate_gstin("27AAPFU0939F1ZW")["valid"])
        self.assertFalse(validate_gstin("")["valid"])


class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    def test_dataset(self):
        with sqlite3.connect(DATA / "invoices.sqlite3") as db:
            totals = [db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in (
                "vendors", "pos", "po_lines", "grns", "grn_lines", "invoices",
            )]
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertGreaterEqual(sum(totals), 500)
        self.assertGreaterEqual(len(list((DATA / "docs").glob("*.txt"))), 30)
        self.assertEqual(len(read_jsonl(DATA / "cases.jsonl")), 20)

    async def test_all_stdio_tools_discover_and_real_tool_calls_retry(self):
        with patch.dict(os.environ, {"DATA_DB": str(DATA / "invoices.sqlite3"),
                                     "DOCS_DIR": str(DATA / "docs")}):
            async with connect() as runtime:
                self.assertEqual(len(runtime[1]), 10)
                trace = io.StringIO()
                trace.next_step = 1
                case = Case(trace, runtime)
                document = await case.call("invoice_get_text", {"invoice_id": "INV-002"})
                self.assertIn("मात्रा", document["text"])
                pos = await case.call("po_get", {"po_id": "PO-002"})
                self.assertEqual(pos["po"]["vendor_id"], "V-002")
                valid = await case.call("validate_gstin", {"gstin": "27AAPFU0939F1ZV"})
                self.assertTrue(valid["valid"])
                with self.assertRaisesRegex(Abstain, "failed twice"):
                    await case.call("po_get", {"wrong_parameter": "PO-002"})
                self.assertEqual(
                    [row["status"] for row in read_trace(trace) if row["event"] == "error"],
                    ["retrying", "failed"],
                )

    async def test_planner_uses_explicit_references_and_asks_a_question_when_missing(self):
        trace = io.StringIO()
        trace.next_step = 1
        case = Case(trace, ({}, {}, None))
        case.think = AsyncMock(side_effect=[
            {"intent": "invoice", "references": []},
            {"intent": "invoice", "references": ["BILL-002"]},
        ])
        with self.assertRaisesRegex(Clarify, r"Which invoice.*\?"):
            await case.reconcile("Reconcile the invoice.")
        case.extract = AsyncMock(side_effect=Abstain("Extraction reached."))
        with self.assertRaisesRegex(Abstain, "Extraction reached"):
            await case.reconcile("How much is payable for supplier invoice number BILL-002?")
        envelope = case.extract.await_args.args[0]
        self.assertEqual(envelope["inputs"]["invoice_reference"], "BILL-002")

    async def test_dispatch_follows_the_model_assignment_and_validates_evidence(self):
        trace = io.StringIO()
        trace.next_step = 1
        schema = {
            "type": "object", "properties": {"po_id": {"type": "string"}},
            "required": ["po_id"],
        }
        tools = {name: {"description": name, "parameters": schema}
                 for name in ("po_get", "grn_by_po")}
        case = Case(trace, ({}, tools, None))
        case.think = AsyncMock(return_value={"1": "grn_by_po", "2": "po_get"})
        case.call = AsyncMock(return_value={"grns": []})
        plan = await case.select_tools(tuple(tools), ["PO header", "Receipt index"])
        with self.assertRaisesRegex(Abstain, "did not return the evidence"):
            await case.execute_goal(plan, "PO header", {"po"}, po_id="PO-002")
        case.call.assert_awaited_once_with("grn_by_po", {"po_id": "PO-002"})
        with self.assertRaisesRegex(Abstain, "cannot accept the available evidence"):
            await case.execute_goal(plan, "Receipt index", {"grns"}, po_id=2)
        self.assertEqual(case.call.await_count, 1)

    async def test_duplicate_case_ids_preserve_existing_output(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "cases.jsonl"
            source.write_text('{"case_id": "same"}\n' * 2, encoding="utf-8")
            result = root / "results.jsonl"
            result.write_text("previous results", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate case ID"):
                await run(source, root)
            self.assertEqual(result.read_text(encoding="utf-8"), "previous results")

    async def test_clarification_has_all_answer_fields_without_guesses(self):
        trace = io.StringIO()
        trace.next_step = 1
        result = await run_case({"case_id": "missing", "input": {"text": ""}}, trace, ({}, {}, None))
        self.assertEqual(result["status"], "needs_clarification")
        self.assertEqual(result["final_answer"], {
            "match_status": None, "exception_codes": None, "payable_amount_inr": None,
            "tax_type": None, "gstin_valid": None, "exception_note": "Which invoice should I reconcile?",
        })

    async def test_retry_success_and_case_failure_isolation(self):
        mocked = AsyncMock(side_effect=[OSError(), SimpleNamespace(is_error=False, structured_content={"ok": True})])
        trace = io.StringIO()
        trace.next_step = 1
        case = Case(trace, ({"tool": SimpleNamespace(call_tool=mocked)}, {}, None))
        self.assertEqual(await case.call("tool", {}), {"ok": True})
        self.assertEqual(mocked.await_count, 2)
        runtime = ({}, {}, None)
        with patch.object(Case, "reconcile", new=AsyncMock(side_effect=[
            Abstain("Tool failed twice."), {"payable_amount_inr": 590},
        ])):
            for index, status in enumerate(("abstained", "answered"), 1):
                next_trace = io.StringIO()
                next_trace.next_step = 1
                result = await run_case({"case_id": str(index), "input": {"text": "Reconcile"}}, next_trace, runtime)
                self.assertEqual(result["status"], status)
                self.assertEqual(read_trace(next_trace)[-1]["event"], "final")


def read_trace(trace):
    return [json.loads(line) for line in trace.getvalue().splitlines()]
