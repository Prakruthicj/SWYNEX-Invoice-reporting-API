# Decisions

Use the supplied fictional practice CSV and dictionary, with unchanged copies in `originals/`. The local API loads a validated snapshot at startup. It reuses the previous task's validation rules and rejects startup if any source row fails.

The dictionary does not identify a currency or fully define tax units. Assume tax_rate is a percentage and unit_price is in unspecified currency units. Calculate each invoice subtotal as quantity times unit price and round to two decimal places using half up rounding. Calculate tax from that subtotal and round it the same way. Sum invoice amounts for reports. Monetary values in responses are decimal strings.

Reports use the calendar date supplied on each invoice. ISO dates, ISO date-times and DD-MM-YYYY are accepted by the validation rules. Date filters use inclusive ISO dates. No timezone conversion is performed.

The API is read only and intended for local demonstration. It listens on the loopback address. Changes to the input require a restart. The API does not provide persistence, authentication or production deployment features.
