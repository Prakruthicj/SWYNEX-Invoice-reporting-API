"""Start the local API, exercise HTTP responses and retain evidence."""
import csv
import json
import subprocess
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"


def expected_summary(rows):
    subtotal = tax = Decimal("0")
    for row in rows:
        base = (Decimal(row["quantity"]) * Decimal(row["unit_price"])).quantize(
            Decimal(".01"), rounding=ROUND_HALF_UP)
        subtotal += base
        tax += (base * Decimal(row["tax_rate"]) / 100).quantize(
            Decimal(".01"), rounding=ROUND_HALF_UP)
    return {"invoice_count": len(rows), "customer_count": len({r["customer_code"] for r in rows}),
            "subtotal": f"{subtotal:.2f}", "tax": f"{tax:.2f}", "total": f"{subtotal + tax:.2f}"}


def main():
    EVIDENCE.mkdir(exist_ok=True)
    with (ROOT / "originals/practice-data.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    customer = rows[0]["customer_code"]
    customer_query = urlencode({"customer_code": customer})
    customer_rows = [r for r in rows if r["customer_code"] == customer]
    cases = [
        ("health", "/health", 200, {"status": "ok", "invoice_count": len(rows)}),
        ("summary", "/reports/summary", 200, expected_summary(rows)),
        ("customer", "/reports/customer?" + customer_query, 200,
         {"customer_code": customer, **expected_summary(customer_rows)}),
        ("filtered_summary", "/reports/summary?" + customer_query, 200, expected_summary(customer_rows)),
        ("date_filter", "/reports/summary?date_from=2026-01-01&date_to=2026-01-01", 200,
         expected_summary([r for r in rows if r["date"] == "2026-01-01"])),
        ("missing_customer", "/reports/customer", 400, {"error": "customer_code is required"}),
        ("unknown_customer", "/reports/customer?customer_code=NO_SUCH_CODE", 404,
         {"error": "Customer code not found"}),
        ("invalid_range", "/reports/summary?date_from=2026-02-01&date_to=2026-01-01", 400,
         {"error": "date_from must be on or before date_to"}),
        ("invalid_date", "/reports/summary?date_from=2026-02-30", 400, None),
        ("pagination", "/invoices?limit=2&offset=1", 200, None),
        ("invalid_limit", "/invoices?limit=0", 400, {"error": "limit must be between 1 and 100"}),
        ("unknown_route", "/missing", 404, {"error": "Route not found"}),
    ]
    server = subprocess.Popen([sys.executable, str(ROOT / "reporting_api.py"), "--port", "0",
                               "--source", str(ROOT / "originals/practice-data.csv"),
                               "--rules", str(ROOT / "rules.json")],
                              cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    report = []
    try:
        info = json.loads(server.stdout.readline())
        base = f"http://127.0.0.1:{info['port']}"
        for name, path, status, expected in cases:
            try:
                with urlopen(base + path, timeout=5) as response:
                    actual_status, body = response.status, json.load(response)
            except HTTPError as exc:
                actual_status, body = exc.code, json.load(exc)
            if name == "pagination":
                match = (body.get("count") == len(rows) and body.get("limit") == 2
                         and body.get("offset") == 1 and len(body.get("items", [])) == 2
                         and [r["invoice_id"] for r in body["items"]]
                         == [r["invoice_id"] for r in rows[1:3]])
            elif name == "invalid_date":
                match = isinstance(body.get("error"), str) and bool(body["error"])
            else:
                match = body == expected
            report.append({"case": name, "request": "GET " + path, "expected_status": status,
                           "expected_body": expected, "observed_status": actual_status,
                           "observed_body": body, "pass": actual_status == status and match})
    finally:
        server.terminate()
        server.communicate(timeout=10)
    (EVIDENCE / "api-checks.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    lookup = {case["case"]: case for case in report}
    with (ROOT / "originals/validation-template.csv").open(encoding="utf-8-sig", newline="") as f:
        template = list(csv.DictReader(f))
    for row in template:
        case = lookup[{"T01": "summary", "T02": "missing_customer", "T03": "invalid_range"}[row["test_id"]]]
        row["expected"] = json.dumps({"status": case["expected_status"], "body": case["expected_body"]})
        row["observed"] = json.dumps({"status": case["observed_status"], "body": case["observed_body"]})
        row["pass_fail"] = "PASS" if case["pass"] else "FAIL"
        row["evidence"] = "evidence/api-checks.json"
    with (EVIDENCE / "validation-template.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(template[0]))
        writer.writeheader()
        writer.writerows(template)
    passed = sum(case["pass"] for case in report)
    print(f"{passed}/{len(report)} API checks passed")
    return 0 if passed == len(report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
