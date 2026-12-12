from typing import Any

from mcp.server import MCPServer

from .db import query

server = MCPServer("erp_db")


@server.tool(structured_output=True)
def po_get(po_id: str) -> dict[str, Any]:
    """Look up the PO header and its vendor by exact PO ID."""
    matches = query("SELECT * FROM pos WHERE po_id = ?", po_id)
    return {"po": matches[0] if matches else None}


@server.tool(structured_output=True)
def po_lines(po_id: str) -> dict[str, Any]:
    """Return the ordered lines, item names and prices for an exact PO ID."""
    return {"po_id": po_id, "lines": query(
        "SELECT * FROM po_lines WHERE po_id = ? ORDER BY line_no", po_id
    )}


@server.tool(structured_output=True)
def grn_by_po(po_id: str) -> dict[str, Any]:
    """Find all goods receipts belonging to the PO. An empty list means no GRN."""
    return {"po_id": po_id, "grns": query(
        "SELECT * FROM grns WHERE po_id = ? ORDER BY grn_id", po_id
    )}


@server.tool(structured_output=True)
def grn_lines(grn_ids: list[str]) -> dict[str, Any]:
    """Return receipt lines for all supplied GRN IDs. Keys are the GRN IDs."""
    return {"receipts": {
        grn_id: query("SELECT * FROM grn_lines WHERE grn_id = ? ORDER BY line_no", grn_id)
        for grn_id in grn_ids
    }}


if __name__ == "__main__":
    server.run(transport="stdio")
