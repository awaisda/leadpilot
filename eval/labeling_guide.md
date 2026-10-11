# Labeling guide (write this first, then label)

Labels are for fictional enquiries only. Never use real customer data.

| Field | Rule |
| --- | --- |
| language | `en`, `ur` (Urdu script), `roman_ur` (Urdu in Latin letters), `mixed` (both scripts, or clear English/Urdu blend) |
| intent | `quote_request` asks price or quotation; `purchase` states they want it installed or bought; `information` asks how things work; `support` is a fault or repair; `spam`; `other` |
| urgency | `immediate` = today, this week, "urgent", "asap", "jaldi", "abhi"; `within_month` = this or next month; `exploring` = just looking; `unknown` = nothing stated |
| budget_signal | Only what the text says. Bill >= 60,000 PKR = `high`, 20,000 to 59,999 = `medium`, below = `low`, no money mentioned = `not_stated` |
| property_type | From the text only; `unknown` if not stated |
| monthly_bill_pkr | Number as PKR (25 hazar = 25000, 1 lakh = 100000). `null` if not stated or if the number is not a monthly bill |
| system_size_kw | Number in kW, else `null` |

Tie-breaks: if two intents fit, prefer the one the customer would act on first (quote_request over information). Ambiguous urgency is `unknown`.

Set: 120 messages, 40 per language. At least 20% mixed-language, incomplete or ambiguous. Per language: 10 dev, 30 test.
Adversarial messages live in `eval/adversarial.jsonl` and are never part of accuracy numbers.
Have a second person label 30 messages and report Cohen's kappa on the categorical fields.
