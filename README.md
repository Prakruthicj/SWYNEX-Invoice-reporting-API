# Invoice reporting API

This local Python API provides read only reports from the supplied fictional invoice dataset. It validates the input at startup and returns JSON responses.

## Setup and run

Use Python 3.11 or newer. No external packages are required. From the project folder run

```powershell
python reporting_api.py
```

The server listens at `http://127.0.0.1:8000`. Open `http://127.0.0.1:8000/reports/summary` in a browser. Press Ctrl+C in the terminal to stop the server.

To reproduce the evidence, run this command in a separate terminal. The check runner starts its own local server and stops it afterward.

```powershell
python check_api.py
```

## Routes

| GET route | Response |
| --- | --- |
| `/health` | Status and loaded invoice count |
| `/reports/summary` | Invoice count, customer count, subtotal, tax and total |
| `/reports/customer?customer_code=Customer%20Code%201` | Summary for one customer |
| `/invoices?limit=2&offset=0` | Page of invoice details |

Reports and invoice lists accept optional `customer_code`, `date_from` and `date_to` filters. Dates use YYYY-MM-DD and both endpoints of the range are included. The customer route requires a customer code. Invoice lists default to 50 rows, with a maximum limit of 100. Invalid parameters return HTTP 400. Unknown routes and unknown customer reports return HTTP 404.

## Evidence

The supplied batch contains 160 invoices and 5 customers. Its report totals are 258819.00 subtotal, 25593.56 tax and 284412.56 total in unspecified currency units.

The 12 local HTTP checks passed. `evidence/api-checks.json` records requests, expected results and observed responses. `evidence/validation-template.csv` records three cases in the supplied layout.

## Files and limitations

- `originals/` contains the supplied practice CSV, field guide and validation template.
- `reporting_api.py` implements the API and calculations.
- `validate_invoices.py` and `rules.json` provide the validation rules reused from the previous task.
- `check_api.py` runs the HTTP checks.
- `DECISIONS.md` records assumptions and limitations.

Tax is assumed to be a percentage. Amounts are rounded per invoice. The source does not specify currency. The server uses a snapshot loaded at startup and is intended for local demonstration. Restart it to load changed data.
