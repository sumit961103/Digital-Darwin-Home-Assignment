from typing import Any

import os
from pathlib import Path

from mcp.server import MCPServer

from .db import query

server = MCPServer("invoice_store")


@server.tool(structured_output=True)
def invoice_list(
    invoice_no: str | None = None, vendor_id: str | None = None,
    fy: str | None = None,
) -> dict[str, Any]:
    """Find invoice index records by invoice number, vendor ID and/or financial year.
    For duplicate detection supply all three fields. Includes every invoice status.
    """
    sql = "SELECT invoice_id, vendor_id, invoice_no, fy, status FROM invoices WHERE 1=1"
    values = []
    for field, value in (("invoice_no", invoice_no), ("vendor_id", vendor_id), ("fy", fy)):
        if value is not None:
            sql += f" AND {field} COLLATE NOCASE = ?"
            values.append(value)
    return {"invoices": query(sql + " ORDER BY invoice_id", *values)}


@server.tool(structured_output=True)
def invoice_get_text(invoice_id: str) -> dict[str, Any]:
    """Find an exact internal invoice ID and return its metadata and OCR text."""
    matches = query("SELECT * FROM invoices WHERE invoice_id = ?", invoice_id)
    if not matches:
        return {"invoice": None, "text": None}
    root = Path(os.environ["DOCS_DIR"]).resolve()
    path = (root / f"{invoice_id}.txt").resolve()
    if path.parent != root:
        raise ValueError("Invoice document must be inside DOCS_DIR")
    return {"invoice": matches[0], "text": path.read_text(encoding="utf-8") if path.is_file() else None}


@server.tool(structured_output=True)
def vendor_search(vendor_id: str | None = None, name: str | None = None) -> dict[str, Any]:
    """Find vendor master records. Prefer the exact vendor_id from the invoice index."""
    if vendor_id is not None:
        return {"vendors": query("SELECT * FROM vendors WHERE vendor_id = ?", vendor_id)}
    if name:
        return {"vendors": query(
            "SELECT * FROM vendors WHERE instr(lower(name), lower(?)) > 0 ORDER BY vendor_id",
            name,
        )}
    return {"vendors": []}


if __name__ == "__main__":
    server.run(transport="stdio")
