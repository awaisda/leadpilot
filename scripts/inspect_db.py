import sqlite3, json
conn = sqlite3.connect('data/leadpilot.db')
conn.row_factory = sqlite3.Row

print("=" * 60)
print("LEAD DETAILS")
print("=" * 60)
cur = conn.cursor()
cur.execute('SELECT * FROM leads ORDER BY created_at DESC LIMIT 5')
for row in cur.fetchall():
    d = dict(row)
    print(f"""
  Name     : {d['name']}
  Phone    : {d['phone_e164']}
  City     : {d['city']}
  Message  : {d['message'][:80]}
  Status   : {d['status']}
  Score    : {d['score']}  Label: {d['label'].upper() if d['label'] else 'N/A'}
  Analysis : {d['analysis_state']}
  Needs Review: {bool(d['needs_review'])}""")

print("\n" + "=" * 60)
print("ML EXTRACTION RESULT")
print("=" * 60)
cur.execute('SELECT * FROM lead_analyses ORDER BY id DESC LIMIT 1')
row = cur.fetchone()
if row:
    d = dict(row)
    ext = json.loads(d['extraction']) if d['extraction'] else {}
    trail = json.loads(d['trail']) if d['trail'] else []
    print(f"""
  Extractor    : {d['source']}
  Model        : {d['model']}
  Latency      : {d['latency_ms']} ms
  
  --- Extracted Fields ---
  Language     : {ext.get('language', 'N/A')}
  Intent       : {ext.get('intent', 'N/A')}
  Urgency      : {ext.get('urgency', 'N/A')}
  Property     : {ext.get('property_type', 'N/A')}
  Budget       : {ext.get('budget_signal', 'N/A')}
  Monthly Bill : PKR {ext.get('monthly_bill_pkr', 'N/A')}
  System kW    : {ext.get('system_size_kw', 'N/A')}
  City         : {ext.get('city', 'N/A')}
  Red Flags    : {ext.get('red_flags', [])}
  Confidence   : {ext.get('confidence', 'N/A')}
  Action       : {ext.get('suggested_action', 'N/A')}
  Summary      : {ext.get('summary', 'N/A')}
  
  --- Adapter Trail ---""")
    for t in trail:
        print(f"    {t}")

print("\n" + "=" * 60)
print("SCORE DETAILS")
print("=" * 60)
cur.execute('SELECT * FROM lead_scores ORDER BY id DESC LIMIT 1')
row = cur.fetchone()
if row:
    d = dict(row)
    factors = json.loads(d['factors']) if d['factors'] else []
    features = json.loads(d['features']) if d['features'] else {}
    print(f"""
  Score    : {d['score']}
  Label    : {d['label'].upper()}
  P(hot)   : {d['p_hot']:.3f}
  Model    : {d['model_version']}
  
  Top Factors:""")
    for f in factors:
        print(f"    - {f}")

conn.close()
print("\n" + "=" * 60)
print(f"  App running at: http://127.0.0.1:8000")
print(f"  Login Page:     http://127.0.0.1:8000/login")
print(f"  Submit Lead:    http://127.0.0.1:8000/apply")
print("=" * 60)
