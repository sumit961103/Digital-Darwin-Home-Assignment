from typing import Any

import re
from decimal import Decimal, ROUND_HALF_UP

from mcp.server import MCPServer

server = MCPServer("ap_rules")
ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MONEY = Decimal("0.01")
NOTES = {
    "E01": "Unit price exceeds the 2% tolerance",
    "E02": "Invoiced quantity exceeds received quantity",
    "E03": "No GRN found",
    "E04": "GST components do not match the supplier state",
    "E05": "Invalid GSTIN",
    "E06": "Duplicate invoice number for vendor and financial year",
    "E07": "Blocked vendor",
}


def gst_checksum(prefix: str) -> str:
    total = 0
    for index, char in enumerate(reversed(prefix)):
        product = ALPHABET.index(char) * (2 if index % 2 == 0 else 1)
        total += sum(divmod(product, 36))
    return ALPHABET[-total % 36]


@server.tool(structured_output=True)
def validate_gstin(gstin: str) -> dict[str, Any]:
    """Check the GSTIN format, state prefix and mod-36 checksum. Supply an empty string for a missing GSTIN."""
    value = gstin.strip().upper()
    valid = bool(
        re.fullmatch(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", value)
        and int(value[:2]) in {*range(1, 39), 97, 99}
        and value[-1] == gst_checksum(value[:-1])
    )
    return {"gstin": value, "valid": valid}


@server.tool(structured_output=True)
def check_line_tolerance(lines: list[dict]) -> dict[str, Any]:
    """Evaluate all reconciled lines. Each needs line_no, invoice_qty, received_qty,
    invoice_price, po_price and gst_rate (the total declared percentage).
    Returns the calculated net and GST per line, with E01/E02 when applicable.
    """
    checked = []
    seen_qty = {}
    for line in lines:
        qty, received, price, po_price, rate = (
            Decimal(str(line[key])) for key in
            ("invoice_qty", "received_qty", "invoice_price", "po_price", "gst_rate")
        )
        if any(not number.is_finite() or number < 0 for number in (qty, received, price, po_price, rate)):
            raise ValueError("Line values must be finite and nonnegative")
        line_no = line["line_no"]
        already_used = seen_qty.get(line_no, Decimal(0))
        available = max(received - already_used, Decimal(0))
        paid_qty = min(qty, available)
        seen_qty[line_no] = already_used + paid_qty
        codes = []
        if abs(price - po_price) > po_price * Decimal("0.02"):
            codes.append("E01")
        if qty > available:
            codes.append("E02")
        net = paid_qty * min(price, po_price)
        checked.append({"line_no": line_no, "codes": codes, "gross": str(net * (1 + rate / 100))})
    return {"input_lines": lines, "lines": checked}


@server.tool(structured_output=True)
def classify_exception(
    po_found: bool, grn_found: bool, state_code: str, tax_components: list[str],
    gstin_valid: bool, duplicate: bool, blocked: bool, checked_lines: list[dict],
) -> dict[str, Any]:
    """Finalize E01–E07, match status and payable. Use actual check_line_tolerance
    output for checked_lines (empty if no matching PO/GRN), and list all declared
    GST component names (CGST, SGST, IGST). Return the statutory tax_type.
    """
    tax_type = "CGST_SGST" if state_code == "27" else "IGST"
    expected = {"CGST", "SGST"} if tax_type == "CGST_SGST" else {"IGST"}
    codes = {code for line in checked_lines for code in line["codes"]}
    for condition, code in (
        (not grn_found, "E03"), (set(tax_components) != expected, "E04"),
        (not gstin_valid, "E05"), (duplicate, "E06"), (blocked, "E07"),
    ):
        if condition:
            codes.add(code)
    if not po_found or not grn_found:
        match = "not_matched"
    else:
        match = "partial" if codes & {"E01", "E02"} else "matched"
    gross = Decimal(0)
    if not codes & {"E03", "E05", "E06", "E07"}:
        gross = sum((Decimal(line["gross"]) for line in checked_lines), Decimal(0))
    return {
        "match_status": match, "exception_codes": sorted(codes),
        "payable_amount_inr": float(gross.quantize(MONEY, rounding=ROUND_HALF_UP)),
        "tax_type": tax_type, "gstin_valid": gstin_valid,
        "exception_note": ". ".join(NOTES[code] for code in sorted(codes)) + "." if codes else "No exceptions.",
    }


if __name__ == "__main__":
    server.run(transport="stdio")
