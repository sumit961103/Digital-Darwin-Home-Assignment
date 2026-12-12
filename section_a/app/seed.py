"""Generate the synthetic SQLite records and invoice OCR corpus."""
import sqlite3
from pathlib import Path

from .servers.ap_rules import ALPHABET, gst_checksum

DATA = Path(__file__).resolve().parents[1] / "data"
ITEMS = ("Steel bracket", "Drive shaft", "Lock washer", "Flange nut", "Seal ring",
         "Coil spring", "Gear housing", "Bearing sleeve")
SCHEMA = """
CREATE TABLE vendors(vendor_id TEXT PRIMARY KEY, name TEXT, gstin TEXT, state_code TEXT, blocked INTEGER);
CREATE TABLE pos(po_id TEXT PRIMARY KEY, vendor_id TEXT REFERENCES vendors);
CREATE TABLE po_lines(po_id TEXT REFERENCES pos, line_no INTEGER, item TEXT, qty NUMERIC,
                      unit_price_inr NUMERIC, PRIMARY KEY(po_id, line_no));
CREATE TABLE grns(grn_id TEXT PRIMARY KEY, po_id TEXT REFERENCES pos);
CREATE TABLE grn_lines(grn_id TEXT REFERENCES grns, line_no INTEGER, qty_received NUMERIC,
                       PRIMARY KEY(grn_id, line_no));
CREATE TABLE invoices(invoice_id TEXT PRIMARY KEY, vendor_id TEXT REFERENCES vendors,
                      invoice_no TEXT, fy TEXT, status TEXT);
CREATE INDEX invoices_identity ON invoices(vendor_id, invoice_no, fy);
"""


def generate():
    docs = DATA / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    target = DATA / "invoices.sqlite3"
    temp = target.with_suffix(".tmp")
    temp.unlink(missing_ok=True)
    with sqlite3.connect(temp) as db:
        db.executescript(SCHEMA)
        db.execute("PRAGMA foreign_keys = ON")
        for number in range(1, 41):
            suffix = f"{number:03}"
            vid, po, grn, inv = (f"{prefix}-{suffix}" for prefix in ("V", "PO", "GRN", "INV"))
            if number in (7, 12, 13):
                vid = "V-006"
            state = "29" if number in (8, 10) else "27"
            prefix = f"{state}ABCDE{int(vid[2:]):04}F1Z"
            gstin = prefix + gst_checksum(prefix)
            if number == 5:
                gstin = prefix + ALPHABET[(ALPHABET.index(gst_checksum(prefix)) + 1) % 36]
            vendor_name = f"Synthetic Supplier {int(vid[2:]):03}"
            if number not in (7, 12, 13):
                master_gstin = prefix + gst_checksum(prefix)
                db.execute("INSERT INTO vendors VALUES (?,?,?,?,?)",
                           (vid, vendor_name, master_gstin, state, int(number in (9, 16))))
            invoice_no = "BILL-006" if number in (7, 12) else f"BILL-{suffix}"
            if number == 13:
                invoice_no = "BILL-001"
            fy = "2025-26" if number == 12 else "2026-27"
            db.execute("INSERT INTO invoices VALUES (?,?,?,?,?)", (inv, vid, invoice_no, fy, "received"))
            db.execute("INSERT INTO pos VALUES (?,?)", (po, vid))
            has_grn = number not in (4, 16)
            if has_grn:
                db.execute("INSERT INTO grns VALUES (?,?)", (grn, po))
            if number == 11:
                db.execute("INSERT INTO grns VALUES (?,?)", ("GRN-011B", po))
            for line_no, item in enumerate(ITEMS, 1):
                price = line_no * 100
                db.execute("INSERT INTO po_lines VALUES (?,?,?,?,?)", (po, line_no, item, 10, price))
                if has_grn:
                    received = 3 if number in (3, 15) and line_no == 1 else 10
                    if number == 11:
                        received = 2
                        db.execute("INSERT INTO grn_lines VALUES (?,?,?)", ("GRN-011B", line_no, 3))
                    db.execute("INSERT INTO grn_lines VALUES (?,?,?)", (grn, line_no, received))
            if number == 20:
                continue  # Indexed but unavailable document.
            components = "IGST 18%" if number in (8, 14) else "CGST 9% + SGST 9%"
            stated_po = "PO-999" if number == 14 else po
            qty = "??" if number == 18 else "5"
            price = {2: "103.00", 10: "102.00", 15: "97.00"}.get(number, "100.00")
            first_item = "Uncatalogued shim" if number == 17 else ITEMS[0]
            mixed = number % 2 == 0
            labels = ("विक्रेता / Supplier", "बीजक / Invoice No", "क्रय आदेश / PO",
                      "मात्रा / Qty", "दर / Unit price INR", "कर / Tax") if mixed else (
                "Supplier", "Invoice No", "PO", "Qty", "Unit price INR", "Tax"
            )
            supplier, invoice_label, po_label, qty_label, price_label, tax = labels
            lines = [
                f"  TAX  INVOICE   ::   {vendor_name}",
                f"{supplier} :: {vendor_name}   |   {invoice_label} :: {invoice_no}",
                f"Financial year  {fy}   |    {po_label} :: {stated_po}",
                f" GSTIN : {gstin}", f"{tax} (applies to all items) :: {components}",
                f"Item  |  {qty_label}  |  {price_label}",
                f" {first_item}   | {qty} |  {price}",
            ]
            if number in (1, 15):
                lines.append(" Drive shaft  |   2  |   200.00")
            (docs / f"{inv}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    temp.replace(target)


if __name__ == "__main__":
    generate()
