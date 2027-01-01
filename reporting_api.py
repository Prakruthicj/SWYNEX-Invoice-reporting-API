"""Local read only invoice reporting API."""
import argparse
import csv
import json
import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from validate_invoices import FIELDS, load_rules, validate_row

CENT = Decimal("0.01")


def calendar_date(value):
    if re.fullmatch(r"[0-9]{2}-[0-9]{2}-[0-9]{4}", value):
        return datetime.strptime(value, "%d-%m-%Y").date()
    if "T" in value:
        return datetime.fromisoformat(value).date()
    return date.fromisoformat(value)


def load_invoices(source, rules_path):
    rules = load_rules(rules_path)
    invoices, seen = [], set()
    with open(source, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        if next(reader, None) != list(FIELDS):
            raise ValueError("Invalid or missing CSV header")
        for row in reader:
            errors = validate_row(row, rules, seen)
            if errors:
                raise ValueError(f"Invalid input at line {reader.line_num}: {errors}")
            ident, day, customer, quantity, price, rate = row
            seen.add(ident)
            subtotal = (Decimal(quantity) * Decimal(price)).quantize(CENT, rounding=ROUND_HALF_UP)
            tax = (subtotal * Decimal(rate) / 100).quantize(CENT, rounding=ROUND_HALF_UP)
            invoices.append({
                "invoice_id": ident, "date": calendar_date(day), "customer_code": customer,
                "quantity": int(quantity), "unit_price": Decimal(price), "tax_rate": Decimal(rate),
                "subtotal": subtotal, "tax": tax, "total": subtotal + tax,
            })
    if not invoices:
        raise ValueError("Input contains no invoices")
    return invoices


def money(value):
    return format(value, ".2f")


def summary(rows):
    return {
        "invoice_count": len(rows),
        "customer_count": len({r["customer_code"] for r in rows}),
        "subtotal": money(sum((r["subtotal"] for r in rows), Decimal(0))),
        "tax": money(sum((r["tax"] for r in rows), Decimal(0))),
        "total": money(sum((r["total"] for r in rows), Decimal(0))),
    }


def serialize(row):
    return {**row, "date": row["date"].isoformat(), "unit_price": str(row["unit_price"]),
            "tax_rate": str(row["tax_rate"]),
            **{key: money(row[key]) for key in ("subtotal", "tax", "total")}}


def filtered(rows, params):
    start = end = None
    for key in ("date_from", "date_to"):
        if key in params:
            value = params[key]
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise ValueError("Dates must use YYYY-MM-DD")
            parsed = date.fromisoformat(value)
            if key == "date_from":
                start = parsed
            else:
                end = parsed
    if start and end and start > end:
        raise ValueError("date_from must be on or before date_to")
    customer = params.get("customer_code")
    if customer is not None and not customer.strip():
        raise ValueError("customer_code cannot be empty")
    return [r for r in rows if (not start or r["date"] >= start)
            and (not end or r["date"] <= end)
            and (customer is None or r["customer_code"] == customer)]


def make_handler(rows):
    class Handler(BaseHTTPRequestHandler):
        def send_json(self, status, payload):
            body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlsplit(self.path)
            allowed = {
                "/health": set(),
                "/reports/summary": {"customer_code", "date_from", "date_to"},
                "/reports/customer": {"customer_code", "date_from", "date_to"},
                "/invoices": {"customer_code", "date_from", "date_to", "limit", "offset"},
            }
            if url.path not in allowed:
                self.send_json(404, {"error": "Route not found"})
                return
            try:
                query = parse_qs(url.query, keep_blank_values=True)
                if set(query) - allowed[url.path] or any(len(v) != 1 for v in query.values()):
                    raise ValueError("Unknown or repeated query parameter")
                params = {k: v[0] for k, v in query.items()}
                if url.path == "/health":
                    self.send_json(200, {"status": "ok", "invoice_count": len(rows)})
                    return
                if url.path == "/reports/customer" and not params.get("customer_code", "").strip():
                    raise ValueError("customer_code is required")
                selected = filtered(rows, params)
                if url.path == "/reports/customer":
                    customer = params["customer_code"]
                    if not any(r["customer_code"] == customer for r in rows):
                        self.send_json(404, {"error": "Customer code not found"})
                        return
                    self.send_json(200, {"customer_code": customer, **summary(selected)})
                elif url.path == "/reports/summary":
                    self.send_json(200, summary(selected))
                else:
                    numbers = {}
                    for key, default in (("limit", "50"), ("offset", "0")):
                        value = params.get(key, default)
                        if not re.fullmatch(r"[0-9]{1,9}", value):
                            raise ValueError("Invalid " + key)
                        numbers[key] = int(value)
                    limit, offset = numbers["limit"], numbers["offset"]
                    if not 1 <= limit <= 100:
                        raise ValueError("limit must be between 1 and 100")
                    self.send_json(200, {"count": len(selected), "limit": limit, "offset": offset,
                                         "items": [serialize(r) for r in selected[offset:offset + limit]]})
            except ValueError as exc:
                self.send_json(400, {"error": str(exc)})

        def log_message(self, format, *args):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="originals/practice-data.csv")
    parser.add_argument("--rules", default="rules.json")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    rows = load_invoices(args.source, args.rules)
    with ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(rows)) as server:
        print(json.dumps({"host": "127.0.0.1", "port": server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
