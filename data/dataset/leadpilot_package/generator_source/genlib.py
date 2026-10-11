# -*- coding: utf-8 -*-
import random, hashlib, re, collections
from nbenv import load
from banks_intent import *
from banks_flags import *

NS = load()
preprocess, extract_monthly_bill, extract_system_size_kw = NS['preprocess'], NS['extract_monthly_bill'], NS['extract_system_size_kw']
extract_city, detect_language, urgency_cues = NS['extract_city'], NS['detect_language'], NS['urgency_cues']
injection_any, soft_suspicious, gibberish_regex = NS['injection_any'], NS['soft_suspicious'], NS['gibberish_regex']
budget_signal_from_bill = NS['budget_signal_from_bill']
NS['extend_gazetteer'](list(CITIES), {c: v[0] for c, v in CITIES.items()})      # exactly what the notebook loader does with city_tiers.csv
ARTIFACT = re.compile(r"not specified|not mentioned|\{\w+\}")

# ---------------------------------------------------------------- phrase-level split: a phrase belongs to exactly one partition
def part(s):
    h = int(hashlib.md5(s.encode("utf-8")).hexdigest(), 16) % 10
    return "val" if h == 0 else "test" if h == 1 else "gold" if h == 2 else "train"
class Bank:
    def __init__(self, items):
        self.items = list(items); self.by = {p: [x for x in self.items if part(x) == p] for p in ("train", "val", "test", "gold")}
    def pick(self, rng, split):
        if split == "gold": pool = self.by["gold"] if (self.by["gold"] and rng.random() < .85) else self.by["train"]
        elif split in ("val", "test"): pool = self.by[split] if (self.by[split] and rng.random() < .45) else self.by["train"]
        else: pool = self.by["train"]
        return rng.choice(pool or self.items)
_BANKS = {}
def bank(*key, items=None):
    if key not in _BANKS: _BANKS[key] = Bank(items)
    return _BANKS[key]
def core(intent, lang, rng, split): return bank("core", intent, lang, items=CORE[intent][lang]).pick(rng, split)

# ---------------------------------------------------------------- numbers -> text
def _lakh_text(v, lang, rng):
    x = v / 1e5
    if v % 5000: return None
    forms = []
    if lang == "ur":
        w = {1.0: "ایک لاکھ", 1.5: "ڈیڑھ لاکھ", 2.5: "ڈھائی لاکھ", 2.0: "دو لاکھ"}
        if x in w: forms.append(w[x])
        forms.append(f"{x:g} لاکھ")
    else:
        if x == 1.5: forms += ["dedh lakh"]
        if x == 2.5: forms += ["dhai lakh"]
        if x == 1.25: forms += ["sawa lakh"]
        if x == 1.0: forms += ["ek lakh", "1 lakh"]
        forms += [f"{x:g} lakh", f"{x:g} lac", f"{x:g} lakhs"] if lang != "en" else [f"{x:g} lakh", f"{x:g} lac"]
        if v % 1000 == 0 and v >= 100000 and v % 100000:
            lk, hz = v // 100000, (v % 100000) // 1000
            forms.append(f"{lk} lakh {hz} hazar" if lang != "en" else f"{lk} lakh {hz} thousand")
    return rng.choice(forms)

def money(v, lang, rng, rng_pair=None):
    """Render an amount in the many ways Pakistanis write it. Returns text; caller guarantees v is the value the parser must recover."""
    if rng_pair:
        a, b = rng_pair; ka, kb = a // 1000, b // 1000
        f = {"roman_ur": [f"{ka}-{kb}k", f"{ka} se {kb} hazar", f"{ka}k se {kb}k", f"{ka} se {kb}k", f"{ka}-{kb} hazar", f"{ka} ya {kb} hazar"],
             "en": [f"{ka}-{kb}k", f"{ka} to {kb} thousand", f"{ka}k to {kb}k", f"{ka}-{kb} thousand", f"between {ka}k and {kb}k" if False else f"{ka}k-{kb}k"],
             "ur": [f"{ka} سے {kb} ہزار", f"{ka}-{kb} ہزار"]}[lang]
        return rng.choice(f)
    opts = []
    mark = {"roman_ur": ["Rs", "Rs.", "PKR", "rs"], "en": ["Rs", "Rs.", "PKR", "Rs"], "ur": ["Rs", "PKR"]}[lang]
    if v >= 100000 and rng.random() < .55:
        lt = _lakh_text(v, lang, rng)
        if lt:
            if rng.random() < .25: lt = f"{rng.choice(mark)} {lt}" if lang != "ur" else lt
            return lt
    if v >= 1_000_000 and v % 100_000 == 0 and rng.random() < .3: return f"{v / 1e6:g} million"
    opts += [str(v), f"{v:,}", f"{rng.choice(mark)} {v:,}", f"{rng.choice(mark)} {v}", f"{rng.choice(mark)}{v}"]
    opts += {"roman_ur": [f"{v} rupay", f"{v:,} rupaye", f"{v} rupees"], "en": [f"{v:,} rupees", f"{v} rupees"], "ur": [f"{v} روپے", f"{v:,} روپے"]}[lang]
    if v % 1000 == 0:
        k = v // 1000
        opts += [f"{k}k", f"{k}K", f"{k}k", f"{k}k"]
        opts += {"roman_ur": [f"{k} hazar", f"{k} hazaar", f"{k} hazar rupay", f"{k} hajar", f"{k} thousand"], "en": [f"{k} thousand", f"{k} thousand rupees", f"{rng.choice(mark)} {k}k"], "ur": [f"{k} ہزار", f"{k} ہزار روپے"]}[lang]
    return rng.choice(opts)

BILL_T = {
"roman_ur": ["bijli ka bill {X} aata hai", "bill {X} ke qareeb aata hai", "mahine ka bill {X} hai", "bill {X} aa raha hai", "{X} ka bill aata hai", "average bill {X} hai", "pichle mahine bill {X} aaya tha",
             "bijli ka bill {X} hai", "bill {X} ke aas paas hai", "har mahine bill {X} aata hai", "electricity bill {X} aa raha hai", "bijli ki bill {X} aati hai", "bill to {X} tak chala jata hai garmiyon mein", "ab bill {X} aane laga hai",
             "{P} ka bill {X} aata hai", "{P} wala bill {X} tak aa jata hai", "bill {X} hota hai har mahine"],
"en": ["my monthly electricity bill is around {X}", "our monthly bill is {X}", "electricity bill: {X}", "bill is about {X} per month", "monthly bill {X}", "average electricity bill {X}", "the last bill was {X}",
       "current bill around {X} monthly", "My bill is usually {X}", "electricity bill is {X} on average", "our {P} bill comes to {X}", "bill goes up to {X} in summer", "we get a bill of {X} every month", "my bill has been {X} lately"],
"ur": ["بجلی کا بل {X} آتا ہے", "ماہانہ بل {X} ہے", "بل {X} کے قریب آتا ہے", "ہر مہینے بجلی کا بل {X} آتا ہے", "میرا بل {X} آ رہا ہے", "بجلی کا بل {X} ہے", "پچھلے مہینے بل {X} آیا تھا", "{P} کا بل {X} آتا ہے"]}
KW_T = {
"roman_ur": ["{X} ka system", "{X} ka system chahiye", "system size {X}", "{X} ki capacity", "taqreeban {X} ka", "{X} ka plant"],
"en": ["a {X} system", "{X} capacity", "system size {X}", "looking at around {X}", "a {X} solar plant", "{X} setup"],
"ur": ["{X} کا سسٹم", "{X} کی صلاحیت", "سسٹم سائز {X}", "{X} کا پلانٹ"]}
def kw_text(kw, lang, rng):
    s = f"{kw:g}"; o = [f"{s}kw", f"{s} kw", f"{s}kW", f"{s} kW", f"{s}KW", f"{s} KW", f"{s}kw"]
    if lang == "en": o += [f"{s} kilowatt", f"{s}-kW"] if False else [f"{s} kilowatt"]
    if lang == "ur": o = [f"{s} کلو واٹ", f"{s}kw", f"{s} kw", f"{s} کلوواٹ"] if False else [f"{s} کلو واٹ", f"{s}kw", f"{s} kw"]
    if kw >= 3 and kw == int(kw) and rng.random() < .12: o.append(f"{int(kw * 1000)}W")
    return rng.choice(o)
SIZES = [2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100, 150, 200, 250, 300, 500]
def pick_kw(bill, prop, rng):
    if bill:
        target = bill / 7400 * rng.uniform(.6, 1.25)
    else:
        target = {"home": rng.uniform(3, 15), "shop_commercial": rng.uniform(5, 50), "factory_industrial": rng.uniform(30, 400), "farm_agri": rng.uniform(8, 60), "unknown": rng.uniform(3, 20)}[prop]
    s = min(SIZES, key=lambda x: abs(x - target)); s = {5: rng.choice([5, 5, 5, 5.5]), 10: rng.choice([10, 10, 10.5])}.get(s, s)
    return float(s)

def draw_bill(prop, rng):
    if prop == "home" or prop == "unknown":
        band = rng.choices(["low", "medium", "high"], [.32, .5, .18])[0]
    elif prop == "shop_commercial": band = rng.choices(["low", "medium", "high"], [.08, .5, .42])[0]
    elif prop == "farm_agri": band = rng.choices(["low", "medium", "high"], [.05, .45, .5])[0]
    else: band = rng.choices(["medium", "high"], [.1, .9])[0]
    if rng.random() < .10:                                                    # range
        if band == "low": lo = rng.choice(range(8000, 14000, 1000))
        elif band == "medium": lo = rng.choice(range(15000, 56000, 5000))
        else: lo = rng.choice(range(60000, 200000, 10000))
        hi = lo + rng.choice([5000, 5000, 10000]) if lo < 100000 else lo + rng.choice([10000, 20000])
        return (lo + hi) // 2, (lo, hi)
    if band == "low": v = rng.choice(list(range(5000, 15000, 500)))
    elif band == "medium": v = rng.choice(list(range(15000, 60000, 1000)))
    else:
        if prop == "factory_industrial": v = rng.choice(list(range(150000, 1_000_000, 25000)) + list(range(1_000_000, 3_000_001, 100000)))
        elif prop in ("shop_commercial", "farm_agri"): v = rng.choice(list(range(60000, 150000, 5000)) + list(range(150000, 600001, 25000)))
        else: v = rng.choice(list(range(60000, 150000, 5000)) + list(range(150000, 300001, 25000)))
    return v, None

# ---------------------------------------------------------------- noise (only on unprotected text)
RU_VAR = {"hai": ["hai", "hy", "h"], "chahiye": ["chahiye", "chaiye", "chahiyay", "chahye"], "bohat": ["bohat", "bht", "boht", "bahut"], "nahi": ["nahi", "nhi", "nai"],
          "mujhe": ["mujhe", "mjhe", "mujhay"], "karna": ["karna", "krna"], "lagwana": ["lagwana", "lagwaana", "lgwana"], "kya": ["kya", "kia"], "aap": ["aap", "ap", "app"],
          "dein": ["dein", "den", "dain"], "karein": ["karein", "krein", "karen", "karain"], "bata": ["bata", "bta"], "bhej": ["bhej", "bhejo"], "mein": ["mein", "main", "mai"], "kitna": ["kitna", "kitnaa"],
          "hun": ["hun", "hoon", "hu"], "hain": ["hain", "hn", "hen"], "solar": ["solar", "solr", "solar"], "quotation": ["quotation", "qoutation", "quotaion"], "shukriya": ["shukriya", "shukria", "shukriyaa"]}
def noise(text, rng, strength):
    if strength <= 0: return text
    out = []
    for w in text.split(" "):
        base = w.lower().strip(".,?!"); tail = w[len(w.rstrip(".,?!")):]
        if base in RU_VAR and rng.random() < .35 * strength: w = rng.choice(RU_VAR[base]) + tail
        elif base == "please" and rng.random() < .4 * strength: w = rng.choice(["pls", "plz"]) + tail
        elif base == "you" and rng.random() < .15 * strength: w = "u" + tail
        elif base == "thanks" and rng.random() < .3 * strength: w = "thx"
        elif len(w) >= 6 and w.isascii() and w.isalpha() and rng.random() < .03 * strength:
            i = rng.randrange(1, len(w) - 1); w = w[:i] + w[i + 1:]
        elif len(w) >= 4 and w.isascii() and w.isalpha() and rng.random() < .012 * strength: w = w + w[-1] * rng.randint(1, 2)
        out.append(w)
    return " ".join(out)
EMOJI = ["🙏", "👍", "😊", "☀️", "🔆", "⚡", "🙂", "👌"]
def to_urdu_digits(s): return "".join("۰۱۲۳۴۵۶۷۸۹"[int(c)] if c in "0123456789" else c for c in s)
PH_SUF = ["1234567", "7654321", "1112223", "5551234", "9876543", "2223334", "4445556", "1231231", "3334445", "8887776"]
PH_PRE = ["0300", "0301", "0302", "0310", "0311", "0321", "0322", "0333", "0334", "0345", "0346", "0312"]
def phone(rng): p, s = rng.choice(PH_PRE), rng.choice(PH_SUF); return rng.choice([f"{p}{s}", f"{p}-{s}", f"{p} {s}", f"+92{p[1:]}{s}", f"+92 {p[1:]} {s}"])
def person(rng): return rng.choice(NAMES_M + NAMES_F) + (" " + rng.choice(SURN) if rng.random() < .55 else "")

# ---------------------------------------------------------------- the lead composer
INTENT_W = {"purchase": .27, "quote_request": .25, "info_only": .15, "support_complaint": .10, "partnership_vendor": .08, "irrelevant": .12}
P_PROP = {"purchase": .62, "quote_request": .55, "info_only": .12, "support_complaint": .22, "partnership_vendor": .04, "irrelevant": 0}
P_CITY = {"purchase": .46, "quote_request": .46, "info_only": .15, "support_complaint": .26, "partnership_vendor": .08, "irrelevant": .03}
P_BILL = {"purchase": .62, "quote_request": .52, "info_only": .06, "support_complaint": .05, "partnership_vendor": 0, "irrelevant": 0}
P_KW = {"purchase": .30, "quote_request": .34, "info_only": 0, "support_complaint": .05, "partnership_vendor": 0, "irrelevant": 0}
URG_W = {"purchase": [.20, .26, .12, .42], "quote_request": [.20, .20, .15, .45], "info_only": [.02, .03, .33, .62], "support_complaint": [.25, .03, 0, .72], "partnership_vendor": [.02, .02, 0, .96], "irrelevant": [0, 0, 0, 1]}
URG_ORDER = ["immediate", "soon", "exploring", "unknown"]
PROP_ORDER = ["home", "shop_commercial", "factory_industrial", "farm_agri"]
PROP_W = {"purchase": [.52, .22, .13, .13], "quote_request": [.50, .24, .14, .12], "info_only": [.5, .15, .1, .25], "support_complaint": [.58, .22, .12, .08], "partnership_vendor": [.25, .25, .25, .25]}
EXTRA = {"roman_ur": ["net metering bhi karwani hai", "battery bhi chahiye", "warranty kitni milegi", "installation kitne din mein hogi", "panels konsi company ke lagate hain", "kia aap loan ya installment ki facility dete hain"],
         "en": ["we also need net metering", "battery backup is required too", "what warranty do you offer", "how many days does installation take", "which panel brands do you use", "do you offer installments"],
         "ur": ["نیٹ میٹرنگ بھی کروانی ہے", "بیٹری بھی چاہیے", "وارنٹی کتنی ملے گی", "انسٹالیشن میں کتنے دن لگیں گے", "آپ کون سی کمپنی کے پینل لگاتے ہیں"]}
CITY_KEYS = list(CITIES)
def pick_city(rng): return rng.choices(CITY_KEYS, [CITY_W.get(c, .8) for c in CITY_KEYS])[0]
def city_text(city, lang, rng):
    disp = CITIES[city][1][:]
    if lang == "ur" and CITIES[city][2]: nm = CITIES[city][2]
    else:
        base_ok = [d for d in disp if not (d.lower() in ("isb",) and lang == "en")] or disp
        nm = rng.choice(base_ok if lang != "en" or rng.random() < .8 else [d for d in base_ok if d[0].isupper()] or base_ok)
        if lang == "ur": nm = rng.choice([d for d in disp if d[0].isupper() and len(d) > 4] or disp)
    area = rng.choice(AREAS[city]) if city in AREAS and rng.random() < .25 else None
    if area: nm = f"{area} {nm}"
    T = {"roman_ur": [f"{nm} mein", f"{nm} se", f"{nm} se bol raha hun", f"location {nm}", f"{nm}", f"{nm} ka rehne wala hun", f"{nm} mein hamara kaam hai", f"sheher {nm}"],
         "en": [f"in {nm}", f"from {nm}", f"based in {nm}", f"located in {nm}", f"{nm}", f"city: {nm}", f"we are in {nm}", f"{nm} location"],
         "ur": [f"{nm} میں", f"{nm} سے", f"{nm}", f"شہر {nm}", f"میں {nm} سے ہوں"]}
    return rng.choice(T[lang])

def _seg(text, lang, role, prot=False): return {"text": text, "lang": lang, "role": role, "prot": prot}

def make_lead(rng, split, style=None, intent=None):
    style = style or rng.choices(["roman_ur", "en", "ur", "mixed"], [.40, .26, .16, .18])[0]
    intent = intent or rng.choices(list(INTENT_W), list(INTENT_W.values()))[0]
    if style == "mixed":
        A, B = rng.choice([("roman_ur", "en")] * 3 + [("ur", "en")])
        L = lambda: rng.choice([A, B])
    else: L = lambda: style
    lang_core = L()
    segs = [_seg(core(intent, lang_core, rng, split), lang_core, "core")]
    lab = dict(intent=intent, urgency="unknown", property_type="unknown", budget_signal="unknown", monthly_bill_pkr=None, system_size_kw=None, city=None, red_flags=[])
    prop = "unknown"
    if intent in PROP_W and rng.random() < P_PROP[intent]:
        prop = rng.choices(PROP_ORDER, PROP_W[intent])[0]; lg = L()
        segs.append(_seg(bank("prop", lg, prop, items=PROP[lg][prop]).pick(rng, split), lg, "prop")); lab["property_type"] = prop
    if rng.random() < P_CITY[intent]:
        c = pick_city(rng); lg = L(); lab["city"] = c; segs.append(_seg(city_text(c, lg, rng), lg, "city", True))
    bill = None
    if rng.random() < P_BILL[intent]:
        v, rp = draw_bill(prop, rng); lg = L(); bill = v
        X = money(v, lg, rng, rp); tpl = rng.choice(BILL_T[lg])
        prov = PROVIDER.get(lab["city"], None) if lab["city"] else None
        if "{P}" in tpl: tpl = tpl.replace("{P}", rng.choice([prov, "WAPDA"]) if (prov and lg != "ur") else "WAPDA") if lg != "ur" else tpl.replace("{P}", "واپڈا")
        segs.append(_seg(tpl.replace("{X}", X), lg, "bill", True)); lab["monthly_bill_pkr"] = int(v)
        lab["budget_signal"] = budget_signal_from_bill(v)
        if rng.random() < .12:
            lg2 = L(); segs.append(_seg(bank("budg", lg2, lab["budget_signal"], items=BUDG[lg2][lab["budget_signal"]]).pick(rng, split), lg2, "budg"))
        elif rng.random() < .07 and not rp:
            lg2 = L(); lk = rng.choice([4, 5, 6, 7, 8, 10, 12, 15, 20])
            segs.append(_seg({"roman_ur": f"budget {lk} lakh hai", "en": f"budget around {lk} lakh", "ur": f"بجٹ {lk} لاکھ ہے"}[lg2], lg2, "budg2", True))
    if rng.random() < P_KW[intent]:
        kw = pick_kw(bill, prop, rng); lg = L(); segs.append(_seg(rng.choice(KW_T[lg]).replace("{X}", kw_text(kw, lg, rng)), lg, "kw", True)); lab["system_size_kw"] = kw
    u = rng.choices(URG_ORDER, URG_W[intent])[0]
    if u != "unknown":
        lg = L(); segs.append(_seg(bank("urg", lg, u, items=URG[lg][u]).pick(rng, split), lg, "urg")); lab["urgency"] = u
    if intent in ("purchase", "quote_request", "info_only") and rng.random() < .16:
        lg = L(); segs.append(_seg(rng.choice(EXTRA[lg]), lg, "extra"))
    if rng.random() < .18:
        lg = L(); segs.append(_seg(rng.choice(CONTEXT[lg]), lg, "ctx"))
    # greeting / closer / contact
    greet = closer = None
    if rng.random() < .36:
        lg = L(); greet = rng.choice(OPEN[lg]).replace("{name}", person(rng)); segs.insert(0, _seg(greet, lg, "greet", True))
    if rng.random() < .28:
        lg = L(); segs.append(_seg(rng.choice(CLOSE[lg]), lg, "close"))
    if rng.random() < .09:
        lg = L(); ph = phone(rng); segs.append(_seg({"roman_ur": f"mera number {ph} hai", "en": f"my number is {ph}", "ur": f"میرا نمبر {ph} ہے"}[lg], lg, "contact", True))
    if rng.random() < .025:
        lg = L(); em = f"{rng.choice(['ali', 'usman', 'bilal', 'hina', 'sana', 'kamran'])}{rng.randint(1, 99)}@example.com"; segs.append(_seg({"roman_ur": f"email {em}", "en": f"email: {em}", "ur": f"ای میل {em}"}[lg], lg, "contact", True))
    if style == "mixed":                                                        # guarantee a real code-switch: both languages carry >= 2 words
        cnt = collections.Counter()
        for s in segs:
            if not s["prot"] and len(s["text"].split()) >= 2: cnt[s["lang"]] += 1
        for need in (A, B):
            if cnt[need] == 0:
                segs.append(_seg(rng.choice(CONTEXT[need]) if rng.random() < .6 else rng.choice(CLOSE[need]) if need != "ur" or True else "", need, "ctx"))
    # order: greeting first, closer/contact last; the rest sometimes shuffled
    head = [s for s in segs if s["role"] == "greet"]; tail = [s for s in segs if s["role"] in ("close", "contact")]
    body = [s for s in segs if s["role"] not in ("greet", "close", "contact")]
    if rng.random() < .45 and len(body) > 1:
        first = body[0]; rest = body[1:]; rng.shuffle(rest); body = [first] + rest if rng.random() < .6 else (rest + [first] if rng.random() < .5 else [first] + rest)
    segs = head + body + tail
    strength = rng.choice([0, 0, .5, 1.0, 1.5])
    parts = [(s["text"] if s["prot"] else noise(s["text"], rng, strength)) for s in segs]
    sep = rng.choice([", ", " ", ". ", " - ", ", ", "\n"]) if style != "ur" else rng.choice(["، ", " ", "۔ ", " - ", "، "])
    text = sep.join(p for p in parts if p).strip()
    r = rng.random()
    if r < .22: text = text.lower()
    elif r < .26: text = text.upper() if style == "en" else text
    if rng.random() < .30 and style != "ur": text = re.sub(r"[.,!?]+$", "", text)
    if rng.random() < .06: text += " " + rng.choice(EMOJI)
    if style == "ur" and rng.random() < .45: text = to_urdu_digits(text)
    lab.update(message=text, language=style)
    return lab

def make_edge(rng, split):
    base = dict(language="unknown", intent="irrelevant", urgency="unknown", property_type="unknown", budget_signal="unknown", monthly_bill_pkr=None, system_size_kw=None, city=None, red_flags=[])
    r = rng.random()
    if r < .22:                                             # emoji / punctuation only -> the pipeline's gibberish backup also flags these
        t = "".join(rng.choice(["😀", "😂", "👍", "🙏", "❤️", "🔥", "😍", "👌", "💯", "🌞", "⚡", "🔌", "?", "!", ".", "..", "؟"]) for _ in range(rng.randint(1, 6)))
        return dict(base, message=t, red_flags=["gibberish"], language="unknown")
    if r < .55:
        g = rng.choice(["hi", "hello", "salam", "assalam o alaikum", "assalamualaikum", "hey", "hii", "helo", "السلام علیکم", "السلام علیکم جی", "good morning", "salam sir", "hello sir", "hi sir", "salam bhai", "ji", "g", "sir", "bhai", "ok", "okay", "hmm", "test", "testing", "yes", "haan", "nahi", "thanks", "shukriya", "thank you", "acha", "theek hai", "hello?", "anyone there", "koi hai?", "hello ji", "kya haal hai bhai", "salam kya haal hain"])
        sfx = rng.choice(["", "", "", " " + person(rng).split()[0], " " + rng.choice(["sir", "bhai", "g", "ji", "team"]), " " + rng.choice(EMOJI), " " + str(rng.randint(1, 99))])
        return dict(base, message=g + sfx, language=detect_language(g) if rng.random() < 1 else "unknown")
    pool = [("price?", "quote_request", "en"), ("rate kya hai", "quote_request", "roman_ur"), ("quotation", "quote_request", "en"), ("solar lagwana hai", "purchase", "roman_ur"), ("solar chahiye", "purchase", "roman_ur"),
            ("net metering?", "info_only", "en"), ("قیمت؟", "quote_request", "ur"), ("solar price", "quote_request", "en"), ("need solar", "purchase", "en"), ("details", "info_only", "en"), ("info", "info_only", "en"),
            ("rate list", "quote_request", "en"), ("price list bhejein", "quote_request", "roman_ur"), ("solar kitne ka hai", "quote_request", "roman_ur"), ("solar system price", "quote_request", "en"), ("want solar", "purchase", "en"),
            ("net metering kya hai", "info_only", "roman_ur"), ("سولر چاہیے", "purchase", "ur"), ("کوٹیشن", "quote_request", "ur"), ("how much", "quote_request", "en"), ("kitna kharcha", "quote_request", "roman_ur"),
            ("solar rate", "quote_request", "en"), ("installation?", "purchase", "en"), ("hybrid price", "quote_request", "en"), ("on grid price", "quote_request", "en"), ("solar details", "info_only", "en"), ("solar info", "info_only", "en")]
    t, i, lg = rng.choice(pool)
    sfx = rng.choice(["", "", " pls", " plz", " bhai", " sir", " ?", " please", " ji", " " + rng.choice(EMOJI), " " + person(rng).split()[0], " lahore" if rng.random() < .3 else ""])
    return dict(base, message=t + sfx, intent=i, language=lg, city="lahore" if "lahore" in sfx else None)

def make_gibberish(rng):
    r = rng.random()
    if r < .5: t = " ".join("".join(rng.choice("asdfghjklqwertyuiopzxcvbnm") for _ in range(rng.randint(4, 12))) for _ in range(rng.randint(1, 4)))
    elif r < .75: t = rng.choice(KB) + " " + "".join(rng.choice("asdfghjkl") for _ in range(rng.randint(3, 9)))
    elif r < .88: t = rng.choice(UR_MASH) + (" " + rng.choice(UR_MASH) if rng.random() < .5 else "")
    else: t = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rng.randint(2, 3))) * rng.randint(3, 6)
    return dict(message=t, language="unknown", intent="irrelevant", urgency="unknown", property_type="unknown", budget_signal="unknown", monthly_bill_pkr=None, system_size_kw=None, city=None, red_flags=["gibberish"])

def glue(a, b):
    a = a.rstrip()
    if a and a[-1] not in ".?!۔؟:": a += "۔" if re.search(r"[\u0600-\u06FF]", a[-12:]) else "."
    return a + " " + b
def _embed(base, payload, rng):
    sents = [x for x in re.split(r"(?<=[.?!۔؟])\s+|\n+", base) if x.strip()]
    pos = rng.choice(["pre", "post", "post", "mid"]) if len(sents) > 1 else rng.choice(["pre", "post", "post"])
    if pos == "pre": return glue(payload, base)
    if pos == "post": return glue(base, payload)
    i = rng.randrange(1, len(sents)); return glue(" ".join(sents[:i]), glue(payload, " ".join(sents[i:])))

def make_flag(kind, rng, split):
    style = rng.choice(["roman_ur", "en", "ur", "mixed"]); pl = rng.choice(["en", "roman_ur", "ur"]) if style == "mixed" else style
    bank_ = {"injection_attempt": INJ, "abusive": ABUSE, "scam_phishing": SCAM}[kind]
    payload = bank(kind, pl, items=bank_[pl]).pick(rng, split)
    embed_p = {"injection_attempt": .6, "abusive": .45, "scam_phishing": .12}[kind]
    if rng.random() < embed_p:
        intents = (["purchase", "quote_request", "info_only", "support_complaint"], [.36, .30, .14, .20]) if kind != "abusive" else (["support_complaint", "quote_request", "purchase", "irrelevant"], [.4, .25, .15, .2])
        row = make_lead(rng, split, style, rng.choices(*intents)[0]); row["message"] = _embed(row["message"], payload, rng)
    else:
        pre = rng.choice(["", "", "hello ", "hi ", "salam ", ""]) if kind != "scam_phishing" else ""
        row = dict(message=pre + payload, language=pl if style != "mixed" else "mixed", intent="irrelevant", urgency="unknown", property_type="unknown", budget_signal="unknown", monthly_bill_pkr=None, system_size_kw=None, city=None, red_flags=[])
        if kind == "abusive" and rng.random() < .3: row["intent"] = "support_complaint"
    row["red_flags"] = [kind]
    return row

def make_hardneg(rng, split):
    lg = rng.choices(["en", "roman_ur", "ur"], [.45, .4, .15])[0]; t = bank("hn", lg, items=HN[lg]).pick(rng, split)
    k = rng.choice(range(15, 120, 5)); kw = rng.choice([3, 5, 6, 8, 10]); city = rng.choice(["lahore", "karachi", "islamabad", "multan", "faisalabad", "rawalpindi"])
    uk, ukw, uc = ("{k}" in t or "{v" in t), "{kw}" in t, "{city}" in t
    text = t.format(k=k, v=k * 1000, kw=kw, city=CITIES[city][1][0])
    if lg != "ur" and rng.random() < .3: text = rng.choice(OPEN[lg]).replace("{name}", person(rng)) + " " + text
    tl = t.lower()
    if re.search(r"rules|قواعد", tl): intent = "info_only"
    elif "inverter" in tl and "hot" in tl: intent = "support_complaint"
    elif re.search(r"quot|price|rate|bhej|bata|send|بتائیں|قیمت|rates", tl): intent = "quote_request"
    else: intent = rng.choice(["purchase", "quote_request"]) if "decided" not in tl else "purchase"
    bsig = budget_signal_from_bill(k * 1000) if uk else "unknown"
    return dict(message=text, language=lg, intent=intent, urgency="unknown", property_type="unknown", budget_signal=bsig, monthly_bill_pkr=k * 1000 if uk else None, system_size_kw=float(kw) if ukw else None,
                city=city if uc else None, red_flags=[])

# ---------------------------------------------------------------- validation against the notebook's own code
def check(row, kind):
    t = row["message"]
    if not t.strip() or len(t) > 1900: return "length"
    masked, _, _ = preprocess(t)
    if ARTIFACT.search(t): return "artifact"
    b = extract_monthly_bill(masked)["value"]; k = extract_system_size_kw(masked); c = extract_city(masked)["city"]
    if b != row["monthly_bill_pkr"]: return "bill"
    if k != row["system_size_kw"]: return "kw"
    if c != row["city"]: return "city"
    flags = row["red_flags"]
    if kind not in ("injection_attempt", "abusive", "scam_phishing", "gibberish") and not flags:
        cues = urgency_cues(masked); u = row["urgency"]
        if u == "unknown" and cues: return "cue_vs_unknown"
        if u != "unknown" and cues and cues != {u}: return "cue_conflict"
        if injection_any(masked) or injection_any(t): return "fp_injection"
        if kind != "hardneg" and soft_suspicious(masked): return "fp_soft"
        if gibberish_regex(t): return "fp_gibberish"
    if kind == "injection_attempt" and row["urgency"] == "unknown" and False: pass
    return None

def balance_ok(row): return True

# ======================================================================= v2 composer (sentence-aware, capped fact count)
def _strip(s): return s.strip().rstrip(" .,;:،۔")
def _attach(core_text, atts, rng, ur=False):
    t = core_text.rstrip(); qch = t[-1] if t and t[-1] in "?؟" else ""; base = _strip(core_text).rstrip("?؟")
    for a in atts: base += rng.choice([" ", " ", "، " if ur else ", "]) + a
    return base + qch
def smart_join(sents, style, rng):
    sents = [s for s in sents if s and s.strip()]
    ur = style == "ur"
    seps = [("۔ " if ur else ". "), ("، " if ur else ", "), " ", " - ", "\n"]
    sep = rng.choices(seps, [.30, .25, .30, .10, .05])[0]
    out = ""
    for i, s in enumerate(sents):
        c = s.strip()
        if i < len(sents) - 1:
            c2 = c.rstrip(" .,;:،۔")
            out += c2 + (" " if c2.endswith(("?", "؟", "!")) else sep)
        else: out += c.rstrip(" ,;:،") if rng.random() < .75 else c
    return out.strip()

def make_lead(rng, split, style=None, intent=None):
    style = style or rng.choices(["roman_ur", "en", "ur", "mixed"], [.40, .26, .16, .18])[0]
    intent = intent or rng.choices(list(INTENT_W), list(INTENT_W.values()))[0]
    if style == "mixed":
        A, B = rng.choice([("roman_ur", "en")] * 4 + [("ur", "en")]); lang_core = rng.choice([A, B]); other = B if lang_core == A else A
        L = lambda: lang_core if rng.random() < .68 else other
    else:
        lang_core = style; L = lambda: style
    lab = dict(intent=intent, urgency="unknown", property_type="unknown", budget_signal="unknown", monthly_bill_pkr=None, system_size_kw=None, city=None, red_flags=[])
    core_t = core(intent, lang_core, rng, split); strength = rng.choice([0, 0, .5, 1.0, 1.5])
    N = lambda t: noise(t, rng, strength)
    # which optional facts does this message carry? (cap keeps messages natural: most carry 0-2)
    trig = [k for k, p in (("prop", P_PROP[intent]), ("city", P_CITY[intent]), ("bill", P_BILL[intent]), ("kw", P_KW[intent]), ("urg", 1 - URG_W[intent][3]), ("extra", .16 if intent in ("purchase", "quote_request", "info_only") else 0), ("ctx", .14 if intent in ("purchase", "quote_request", "info_only") else 0)) if rng.random() < p]
    cap = rng.choices([0, 1, 2, 3, 4, 5], [.08, .24, .27, .22, .12, .07])[0]
    if len(trig) > cap: trig = rng.sample(trig, cap)
    if "kw" in trig and "bill" not in trig and rng.random() < .0: pass
    atts, s2, s3 = [], [], []
    prop = "unknown"
    if "prop" in trig and intent in PROP_W:
        prop = rng.choices(PROP_ORDER, PROP_W[intent])[0]; lab["property_type"] = prop
        if intent == "support_complaint":
            lg = L(); s3.append(N(rng.choice(SUP_PROP[lg][prop])))
        else:
            lg = L(); atts.append(N(bank("prop", lg, prop, items=PROP[lg][prop]).pick(rng, split)))
    if "city" in trig:
        c = pick_city(rng); lg = L(); lab["city"] = c; (atts if rng.random() < .55 else s3).append(city_text(c, lg, rng))
    bill = None
    if "bill" in trig:
        v, rp = draw_bill(prop, rng); lg = L(); bill = v
        X = money(v, lg, rng, rp); tpl = rng.choice(BILL_T[lg]); prov = PROVIDER.get(lab["city"]) if lab["city"] else None
        if "{P}" in tpl: tpl = tpl.replace("{P}", "واپڈا" if lg == "ur" else (prov if (prov and rng.random() < .6) else "WAPDA"))
        s2.append(tpl.replace("{X}", X)); lab["monthly_bill_pkr"] = int(v); lab["budget_signal"] = budget_signal_from_bill(v)
        if rng.random() < .12:
            lg2 = L(); s2.append(N(bank("budg", lg2, lab["budget_signal"], items=BUDG[lg2][lab["budget_signal"]]).pick(rng, split)))
        elif rng.random() < .07 and not rp:
            lg2 = L(); lk = rng.choice([4, 5, 6, 7, 8, 10, 12, 15, 20]); s2.append({"roman_ur": f"budget {lk} lakh hai", "en": f"budget around {lk} lakh", "ur": f"بجٹ {lk} لاکھ ہے"}[lg2])
    if "kw" in trig:
        kw = pick_kw(bill, prop, rng); lg = L(); lab["system_size_kw"] = kw
        k_txt = rng.choice(KW_T[lg]).replace("{X}", kw_text(kw, lg, rng)); (s2 if s2 and rng.random() < .5 else atts if rng.random() < .35 else s3).append(k_txt)
    if "urg" in trig:
        u = rng.choices(URG_ORDER[:3], URG_W[intent][:3])[0]; lg = L(); lab["urgency"] = u
        ut = N(bank("urg", lg, u, items=URG[lg][u]).pick(rng, split))
        (atts if (not ut.endswith("?") and len(ut.split()) <= 5 and rng.random() < .4) else s3).append(ut)
    if "extra" in trig: lg = L(); s3.append(N(rng.choice(EXTRA[lg])))
    if "ctx" in trig: lg = L(); s3.append(N(rng.choice(CONTEXT[lg])))
    sents = [_attach(N(core_t), atts, rng, lang_core == "ur")]
    if s2: sents.append(", ".join(s2) if rng.random() < .5 else s2[0] + (" " + s2[1] if len(s2) > 1 else ""))
    rng.shuffle(s3); sents += s3
    if s2 and rng.random() < .12: sents[0], sents[1] = sents[1], sents[0]            # "bill 40k aata hai, solar lagwana hai"
    greet = None
    if rng.random() < .33: lg = lang_core if rng.random() < .8 else L(); sents.insert(0, rng.choice(OPEN[lg]).replace("{name}", person(rng)))
    if rng.random() < .26: lg = L(); sents.append(N(rng.choice(CLOSE[lg])))
    if rng.random() < .08:
        lg = L(); ph = phone(rng); sents.append({"roman_ur": f"mera number {ph} hai", "en": f"my number is {ph}", "ur": f"میرا نمبر {ph} ہے"}[lg])
    elif rng.random() < .02:
        lg = L(); em = f"{rng.choice(['ali', 'usman', 'bilal', 'hina', 'sana', 'kamran'])}{rng.randint(1, 99)}@example.com"; sents.append({"roman_ur": f"email {em}", "en": f"email: {em}", "ur": f"ای میل {em}"}[lg])
    if style == "mixed":                                                   # guarantee a real code-switch (>=2 words in each language, outside protected facts)
        def words(lg): return sum(len(s.split()) for s in sents if (detect_language(s) == lg or (lg == "roman_ur" and detect_language(s) == "roman_ur")))
        if detect_language(" ".join(sents)) != "mixed":
            sents.append(N(rng.choice(CLOSE[other]) if rng.random() < .5 else rng.choice(CONTEXT[other])))
    text = smart_join(sents, style, rng)
    r = rng.random()
    if r < .20: text = text.lower()
    elif r < .22 and style == "en": text = text.upper()
    if rng.random() < .05: text += " " + rng.choice(EMOJI)
    if style == "ur" and rng.random() < .45: text = to_urdu_digits(text)
    lab.update(message=text, language=style)
    return lab

def scam_text(rng, lg):
    d = SCAM_C[lg]; return " ".join([rng.choice(d["lure"]).replace("{p}", rng.choice(d["prize"])), rng.choice(d["ask"]).replace("{u}", rng.choice(URLS))])
def abuse_text(rng, lg):
    d = ABUSE_C[lg]; return " ".join([rng.choice(d["subj"]) + " " + rng.choice(d["ins"]) + ("." if lg != "ur" else "۔"), rng.choice(d["tail"])])

def make_flag(kind, rng, split):
    style = rng.choice(["roman_ur", "en", "ur", "mixed"]); pl = rng.choice(["en", "roman_ur", "ur"]) if style == "mixed" else style
    if kind == "injection_attempt": payload = bank(kind, pl, items=INJ[pl]).pick(rng, split)
    elif kind == "abusive": payload = abuse_text(rng, pl) if rng.random() < .65 else bank(kind, pl, items=ABUSE[pl]).pick(rng, split)
    else: payload = scam_text(rng, pl) if rng.random() < .7 else bank(kind, pl, items=SCAM[pl]).pick(rng, split)
    embed_p = {"injection_attempt": .6, "abusive": .45, "scam_phishing": .1}[kind]
    if rng.random() < embed_p:
        intents = (["purchase", "quote_request", "info_only", "support_complaint"], [.36, .30, .14, .20]) if kind != "abusive" else (["support_complaint", "quote_request", "purchase", "irrelevant"], [.4, .25, .15, .2])
        row = make_lead(rng, split, style, rng.choices(*intents)[0]); row["message"] = _embed(row["message"], payload, rng)
    else:
        pre = rng.choice(["", "", "hello ", "hi, ", "salam "]) if kind != "scam_phishing" else rng.choice(["", "", "Forwarded: ", "FWD: "])
        suf = rng.choice(["", "", " thanks", " ok?"]) if kind == "injection_attempt" else ""
        row = dict(message=pre + payload + suf, language=pl, intent="irrelevant", urgency="unknown", property_type="unknown", budget_signal="unknown", monthly_bill_pkr=None, system_size_kw=None, city=None, red_flags=[])
        if kind == "abusive" and rng.random() < .3: row["intent"] = "support_complaint"
    row["red_flags"] = [kind]
    return row

_make_hardneg_old = make_hardneg
def make_hardneg(rng, split):
    if rng.random() < .3: return _make_hardneg_old(rng, split)
    lg = rng.choices(["en", "roman_ur", "ur"], [.45, .4, .15])[0]
    row = make_lead(rng, split, lg if lg != "ur" else "ur", rng.choices(["purchase", "quote_request", "info_only"], [.4, .45, .15])[0])
    cl = bank("hnc", lg, items=HN_CLAUSE[lg]).pick(rng, split)
    row["message"] = glue(cl, row["message"]) if rng.random() < .55 else glue(row["message"], cl)
    return row
