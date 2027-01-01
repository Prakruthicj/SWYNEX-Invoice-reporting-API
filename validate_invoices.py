"""Run configurable validation on a fictional invoice CSV."""
import argparse
import csv
import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

FIELDS = ("invoice_id", "date", "customer_code", "quantity", "unit_price", "tax_rate")
INTEGER = re.compile(r"[+-]?[0-9]+")
DECIMAL = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")


def load_rules(path):
    rules = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    for name in ("quantity_min", "unit_price_min", "tax_rate_min", "tax_rate_max"):
        rules[name] = Decimal(str(rules[name]))
        if not rules[name].is_finite():
            raise ValueError("Nonfinite rule: " + name)
    if (rules["quantity_min"] < 1 or rules["quantity_min"] != rules["quantity_min"].to_integral_value()
            or rules["unit_price_min"] < 0 or rules["tax_rate_min"] < 0
            or rules["tax_rate_max"] < rules["tax_rate_min"]):
        raise ValueError("Invalid numeric rule bounds")
    if (type(rules["unique_invoice_id"]) is not bool
            or type(rules["allow_iso_datetime"]) is not bool
            or not isinstance(rules["date_formats"], list) or not rules["date_formats"]
            or not all(isinstance(fmt, str) and fmt in ("%Y-%m-%d", "%d-%m-%Y")
                       for fmt in rules["date_formats"])):
        raise ValueError("Invalid date or uniqueness rule")
    return rules


def valid_date(value, rules):
    for fmt in rules["date_formats"]:
        try:
            parsed = datetime.strptime(value, fmt)
            if parsed.strftime(fmt) == value:
                return True
        except ValueError:
            pass
    if rules["allow_iso_datetime"] and re.match(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T", value):
        try:
            datetime.fromisoformat(value)
            return True
        except ValueError:
            pass
    return False


def validate_row(row, rules, seen):
    if len(row) != len(FIELDS):
        return [{"field": "row", "code": "column_count"}]
    errors = []
    values = dict(zip(FIELDS, row))

    def error(field, code):
        errors.append({"field": field, "code": code})

    for field, value in values.items():
        if not value.strip():
            error(field, "required")
    ident = values["invoice_id"]
    if ident.strip() and rules["unique_invoice_id"] and ident in seen:
        error("invoice_id", "duplicate")
    if values["date"].strip() and not valid_date(values["date"], rules):
        error("date", "invalid_date")
    for field, pattern, minimum, maximum in (
        ("quantity", INTEGER, rules["quantity_min"], None),
        ("unit_price", DECIMAL, rules["unit_price_min"], None),
        ("tax_rate", DECIMAL, rules["tax_rate_min"], rules["tax_rate_max"]),
    ):
        value = values[field]
        if not value.strip():
            continue
        if not pattern.fullmatch(value):
            error(field, "invalid_type")
            continue
        try:
            number = Decimal(value)
            if number < minimum or (maximum is not None and number > maximum):
                error(field, "out_of_range")
        except InvalidOperation:
            error(field, "invalid_type")
    return errors


def run(source, rules_path, output_dir):
    source, rules_path, folder = Path(source), Path(rules_path), Path(output_dir)
    rules = load_rules(rules_path)
    paths = [folder / name for name in
             ("accepted.csv", "rejected.csv", "validation-log.jsonl", "summary.json")]
    if any(p.resolve() in (source.resolve(), rules_path.resolve()) for p in paths):
        raise ValueError("Input and rule files must differ from output files")
    folder.mkdir(parents=True, exist_ok=True)
    accepted = rejected = 0
    fatal = None
    seen = set()
    with paths[0].open("w", encoding="utf-8", newline="") as good, \
         paths[1].open("w", encoding="utf-8", newline="") as bad, \
         paths[2].open("w", encoding="utf-8", newline="") as log:
        good_csv, bad_csv = csv.writer(good), csv.writer(bad)
        good_csv.writerow(FIELDS)
        bad_csv.writerow(("record", "line", "errors_json", "values_json"))

        def event(**entry):
            log.write(json.dumps(entry, ensure_ascii=True) + "\n")

        try:
            with source.open(encoding="utf-8-sig", newline="") as src:
                reader = csv.reader(src, strict=True)
                header = next(reader, None)
                if header != list(FIELDS):
                    fatal = "empty_input" if header is None else "invalid_header"
                else:
                    record = 0
                    while True:
                        line = reader.line_num + 1
                        row = next(reader, None)
                        if row is None:
                            break
                        record += 1
                        errors = validate_row(row, rules, seen)
                        if errors:
                            rejected += 1
                            bad_csv.writerow((record, line, json.dumps(errors), json.dumps(row)))
                            event(event="rejected", record=record, line=line, errors=errors)
                        else:
                            accepted += 1
                            seen.add(row[0])
                            good_csv.writerow(row)
                            event(event="accepted", record=record, line=line)
                    if record == 0:
                        fatal = "no_records"
        except FileNotFoundError:
            fatal = "missing_input"
        except (csv.Error, UnicodeError):
            fatal = "invalid_csv_or_encoding"
        except OSError:
            fatal = "io_error"
        if fatal:
            event(event="fatal", reason=fatal)
        summary = {"accepted": accepted, "rejected": rejected, "fatal": fatal}
        event(event="summary", **summary)
    paths[3].write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source")
    cli.add_argument("--rules", required=True)
    cli.add_argument("--output-dir", required=True)
    args = cli.parse_args()
    summary = run(args.source, args.rules, args.output_dir)
    print(json.dumps(summary))
    return 2 if summary["fatal"] else 1 if summary["rejected"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
