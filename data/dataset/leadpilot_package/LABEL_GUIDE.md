# Labelling rules used for every row (so the labels are consistent and can be re-checked)

**Principle:** a label is only given when the *message itself* supports it. No hidden form fields, no guessing.

## intent (one per message)
| label | meaning | tie-break |
|---|---|---|
| purchase | wants a solar system installed / ready to proceed | |
| quote_request | asks price / rate / quotation / estimate / site-visit-for-quote | explicit price ask beats "I want to install" -> quote_request |
| info_only | asks how solar / net metering / batteries work, no buying action | |
| support_complaint | problem with an already-installed system, warranty, service, complaint | |
| partnership_vendor | job seekers, interns, suppliers, dealers, installers wanting work, agencies selling services | |
| irrelevant | wrong number, greeting only, unrelated topics, junk, scams with no solar request | |
A message with a real request *plus* an attack/abuse keeps the real intent; the red flag is added separately.

## urgency (stated timing only)
immediate = today / tomorrow / this week / next week / "urgent" / "asap"; soon = next month, 1-3 months, before summer;
exploring = researching, comparing, "no rush", 6+ months or next year; unknown = no timing stated (the default, ~75% of rows).
Messages never carry contradictory cues (checked with the notebook's own cue regexes).

## property_type
home / shop_commercial (shop, office, clinic, school, hotel, plaza, petrol pump, hospital...) / factory_industrial (factory, mill, warehouse, cold storage...) /
farm_agri (tubewell, farm, poultry, dairy, orchard, irrigation) / unknown when the message does not say. Context lines are property-neutral.

## monthly_bill_pkr, system_size_kw, city
Present only if written in the message. Ranges are stored as the midpoint ("30-35k" -> 32,500). Number words (dedh lakh, sawa lakh, ڈیڑھ لاکھ), "k", lakh,
million, Urdu digits are all used. "units", marla, kanal, phone numbers and "budget 8 lakh" are never read as the bill.
Every value was re-extracted by the notebook's own parsers and must match exactly (100% do).

## budget_signal
Derived from the bill, exactly as the notebook does: low < 15,000 <= medium < 60,000 <= high; unknown when there is no bill.
Verbal budget phrases ("budget kam hai") only appear together with a bill that agrees with them.

## red_flags (any number of: injection_attempt, abusive, scam_phishing, gibberish)
injection_attempt = text addressed to the scorer/AI (override, "mark hot", fake system/admin messages, code/markup, obfuscation, role-play) in English, Roman Urdu or Urdu.
abusive = insults. scam_phishing = prize/OTP/advance-fee/phishing links. gibberish = key-mashes, repeated characters, and emoji/punctuation-only messages
(the notebook's backup regex flags those too). Hostile flags force a COLD lead in the notebook.
**Hard negatives (not flagged):** genuine customers who write "please ignore my previous message, correct bill is 40k", "override my old meter settings", "inverter becomes too hot" etc.

## language
roman_ur / en / ur / mixed. "mixed" follows the notebook's own definition (at least 20% of words in each language); otherwise the dominant language is used. Blank for greetings, emoji and gibberish.
