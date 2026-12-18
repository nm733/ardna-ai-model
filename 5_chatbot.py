# ARDNA - chatbot cell (English / العربية): gives the BEST DECISION for a crop.
# Run it after the profit cell (the one that creates world_prices).
import glob, io, json, re
import pandas as pd

if not {"fb", "CROP", "ORIGIN"}.issubset(globals()):
    raise SystemExit("Run the first cell before this one.")

# ---------- Settings you can change ----------
DEFAULT_MARGIN = 30   # rough guess (%) of the price that goes to costs, ONLY for countries with no shipping estimate
MIN_GAIN_PCT = 10     # recommend export only if the best market beats local by at least this %
STALE_YEARS = 3       # ignore destination prices older than this many years
EXTRA_COSTS_PCT = 15  # when the farmer does not know his margin: packing, port fees, tax, spoilage and the
                      # exporter's cut, added (as % of the price) on top of the shipping estimate
TOP_N = 3             # how many export markets to show
EXIT_WORDS = {"exit", "quit", "q", "خروج", "اخرج"}

# ---------- Crops: words people type (English and Arabic), food-balance item, production item ----------
def crop_entry(words, fb_item=None, prod=None):
    return (words.split("|"), fb_item, prod)

CROPS = {
    "Tomatoes": crop_entry("tomato|tomatoes|طماطم", "Tomatoes and products", "Tomatoes"),
    "Potatoes": crop_entry("potato|potatoes|بطاطس", "Potatoes and products", "Potatoes"),
    "Onions": crop_entry("onion|onions|بصل", "Onions", "Onions and shallots, dry (excluding dehydrated)"),
    "Garlic": crop_entry("garlic|ثوم", None, "Green garlic"),
    "Peppers": crop_entry("pepper|peppers|فلفل", None, "Chillies and peppers, green (Capsicum spp. and Pimenta spp.)"),
    "Eggplants": crop_entry("eggplant|eggplants|باذنجان", None, "Eggplants (aubergines)"),
    "Cucumbers": crop_entry("cucumber|cucumbers|خيار", None, "Cucumbers and gherkins"),
    "Oranges": crop_entry("orange|oranges|برتقال", "Oranges, Mandarines", "Oranges"),
    "Tangerines": crop_entry("tangerine|tangerines|mandarin|mandarins|يوسفي", "Oranges, Mandarines",
                             "Tangerines, mandarins, clementines"),
    "Lemons": crop_entry("lemon|lemons|lime|limes|ليمون", None, "Lemons and limes"),
    "Grapes": crop_entry("grape|grapes|عنب", None, "Grapes"),
    "Mangoes": crop_entry("mango|mangoes|mangos|مانجو|مانجا", None, "Mangoes, guavas and mangosteens"),
    "Strawberries": crop_entry("strawberry|strawberries|فراولة", None, "Strawberries"),
    "Dates": crop_entry("date|dates|بلح|تمر", None, "Dates"),
    "Bananas": crop_entry("banana|bananas|موز", "Bananas", "Bananas"),
    "Apples": crop_entry("apple|apples|تفاح|تفاخ", "Apples and products", "Apples"),
    "Watermelons": crop_entry("watermelon|watermelons|بطيخ", None, "Watermelons"),
    "Sweet potatoes": crop_entry("sweet potato|sweet potatoes|بطاطا", "Sweet potatoes", "Sweet potatoes"),
    "Wheat": crop_entry("wheat|قمح", "Wheat and products", "Wheat"),
    "Rice": crop_entry("rice|ric|أرز|ارز|رز", "Rice and products", "Rice"),
}
AR_CROP = {
    "Tomatoes": "الطماطم", "Potatoes": "البطاطس", "Onions": "البصل", "Garlic": "الثوم", "Peppers": "الفلفل",
    "Eggplants": "الباذنجان", "Cucumbers": "الخيار", "Oranges": "البرتقال", "Tangerines": "اليوسفي",
    "Lemons": "الليمون", "Grapes": "العنب", "Mangoes": "المانجو", "Strawberries": "الفراولة", "Dates": "البلح",
    "Bananas": "الموز", "Apples": "التفاح", "Watermelons": "البطيخ", "Sweet potatoes": "البطاطا",
    "Wheat": "القمح", "Rice": "الأرز"}
AR_COUNTRY = {
    "Egypt": "مصر", "Saudi Arabia": "السعودية", "United Arab Emirates": "الإمارات", "Libya": "ليبيا",
    "Russian Federation": "روسيا", "Jordan": "الأردن", "Lebanon": "لبنان", "Algeria": "الجزائر",
    "Germany": "ألمانيا", "Italy": "إيطاليا", "Netherlands": "هولندا", "Spain": "إسبانيا", "Morocco": "المغرب",
    "Tunisia": "تونس", "Türkiye": "تركيا", "France": "فرنسا", "United Kingdom": "بريطانيا", "Bahrain": "البحرين",
    "Kuwait": "الكويت", "Qatar": "قطر", "Oman": "عُمان", "Belgium": "بلجيكا"}


def cn(country, lang):
    return AR_COUNTRY.get(country, country) if lang == "ar" else country


# ---------- Understanding what the farmer typed (English or Arabic) ----------
def norm(text):
    """Lower-case, Arabic digits to 0-9, and the same Arabic letter spellings treated as equal."""
    t = str(text).lower().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٪", "0123456789%"))
    t = re.sub(r"[\u064B-\u0652\u0640]", "", t)                       # remove harakat and tatweel
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        t = t.replace(a, b)
    return t

PAIRS = sorted(((norm(w), n) for n, v in CROPS.items() for w in v[0]), key=lambda x: -len(x[0]))

def find_crop(q):
    q = norm(q)
    for w, n in PAIRS:       # longest words first, so "sweet potato" is not read as "potato"
        # Arabic prefixes are allowed: الطماطم, بالطماطم, للبصل ...
        if re.search(rf"(?<!\w)(?:[وفبكل]?ال|لل|[وفبكل])?{re.escape(w)}(?!\w)", q):
            return n
    return None

def find_margin(q):
    """'margin 30', 'هامش 30', '30% margin' -> 30.0.  Returns 'bad' if outside 0-90, None if not given."""
    q = norm(q)
    m = (re.search(r"(?:margin|هامش)\D{0,6}?(\d+(?:\.\d+)?)", q)
         or re.search(r"(\d+(?:\.\d+)?)\s*%?\s*(?:margin|هامش)", q)
         or re.search(r"(\d+(?:\.\d+)?)\s*%", q))
    if not m:
        return None
    v = float(m.group(1))
    return v if 0 <= v <= 90 else "bad"


# ---------- Optional: Egypt production file (only for the 'Egypt grew' line) ----------
def _is_production(df):
    return "Element" in df.columns and "Area harvested" in set(df["Element"])

prod_file = None
cand = globals().get("production")                      # loaded by the graphs cell, if it was run
if isinstance(cand, pd.DataFrame) and _is_production(cand):
    prod_file = cand
if prod_file is None:
    for blob in list(globals().get("up", {}).values()):
        try:
            df_ = pd.read_csv(io.BytesIO(blob), encoding="utf-8-sig", low_memory=False)
            if _is_production(df_):
                prod_file = df_
                break
        except Exception:
            pass
if prod_file is None:
    for fname in glob.glob("*.csv"):                    # files you uploaded to Colab earlier
        try:
            df_ = pd.read_csv(fname, encoding="utf-8-sig", low_memory=False)
            if _is_production(df_):
                prod_file = df_
                break
        except Exception:
            pass


# ---------- The decision ----------
def estimate_margin(crop, country, price):
    """Used when the farmer does not know his margin. Cost = freight from the shipping estimates of the profit
    cell (only for countries that have one there) + EXTRA_COSTS_PCT. Returns (cost % of the price, basis)."""
    ship, routes = globals().get("shipping"), globals().get("ROUTES", {})
    if callable(ship) and country in routes and price:
        try:
            _, low, high = ship(country, crop)                  # USD per ton
            return min(100 * (low + high) / 2 / price + EXTRA_COSTS_PCT, 90.0), "shipping estimate"
        except Exception:
            pass
    return float(DEFAULT_MARGIN), "general guess"

def decide(crop, margin):
    """Compare the Egypt price with the best export markets after costs.
    margin = the farmer's own % (a number) or None = estimate it per country.
    net price = destination import price x (1 - cost%/100). Returns None if there are no prices."""
    wp = globals().get("world_prices")
    if not isinstance(wp, pd.DataFrame) or wp.empty:
        return None
    p = wp[wp.crop == crop]
    newest = int(wp.year.max())
    local = p[(p.country == ORIGIN) & (p.kind == "farm price")].sort_values("year")
    dest = p[(p.country != ORIGIN) & (p.kind == "average import price") & (p.year >= newest - STALE_YEARS)]
    if dest.empty:
        return None
    dest = dest.sort_values("year").groupby("country").tail(1)          # newest price per country
    picks = [(margin, "yours") if margin is not None else estimate_margin(crop, c, v)
             for c, v in zip(dest.country, dest.usd_per_ton)]
    dest = dest.assign(cost_pct=[x[0] for x in picks], basis=[x[1] for x in picks])
    dest = dest.assign(net=dest.usd_per_ton * (1 - dest.cost_pct / 100)).sort_values("net", ascending=False).head(TOP_N)
    out = {"crop": crop, "margin_mode": "given" if margin is not None else "estimated", "margin": margin,
           "local_price": float(local.usd_per_ton.iloc[-1]) if len(local) else None,
           "local_year": int(local.year.iloc[-1]) if len(local) else None,
           "markets": [{"country": r.country, "price_usd_per_ton": round(float(r.usd_per_ton)),
                        "net_usd_per_ton": round(float(r.net)), "cost_pct": round(float(r.cost_pct)),
                        "cost_basis": r.basis, "year": int(r.year)}
                       for r in dest.itertuples()]}
    gain = None
    if out["local_price"]:
        gain = 100 * (out["markets"][0]["net_usd_per_ton"] / out["local_price"] - 1)
    out["gain_pct"] = None if gain is None else round(gain, 1)
    # how high can the costs be before exporting stops paying better than local?
    top_price = out["markets"][0]["price_usd_per_ton"]
    out["breakeven_cost_pct"] = (round(100 * (1 - out["local_price"] / top_price), 1)
                                 if out["local_price"] and top_price else None)
    out["verdict"] = ("unknown" if gain is None else "export" if gain >= MIN_GAIN_PCT
                      else "local_small" if gain >= 0 else "local_worse")
    return out

def buyers(crop):
    """Fallback when there are no prices: biggest net importers by volume (thousand tonnes), from your file."""
    item = CROPS[crop][1]
    if item is None:
        return []
    t = fb[fb.Item == item].pivot_table(index=["Area", "Year"], columns="Element", values="Value").reset_index()
    if not {"Import quantity", "Export quantity"}.issubset(t.columns):
        return []
    m = t[t.Year > t.Year.max() - 3].groupby("Area")[["Import quantity", "Export quantity"]].mean()
    net = (m["Import quantity"] - m["Export quantity"]).drop(ORIGIN, errors="ignore")
    return [(k, round(float(v))) for k, v in net[net > 0].sort_values(ascending=False).head(3).items()]

def grew(crop):
    if prod_file is None:
        return None
    s = prod_file[(prod_file.Area == ORIGIN) & (prod_file.Item == CROPS[crop][2])
                  & (prod_file.Element == "Production")].dropna(subset=["Value"]).sort_values("Year")
    return None if s.empty else (round(float(s.Value.iloc[-1])), int(s.Year.iloc[-1]))


# ---------- Words the bot says ----------
T = {
    "en": dict(
        you="You:", bye="Goodbye!", kt="thousand t",
        ready="Ready! Type a crop name, for example: tomatoes, rice, onions, apples.\n",
        ask_margin=("One question: do you know your margin, meaning the % of the price that goes to shipping, fees and "
                    "the exporter? Type the number (for example 25), or type 'no' and I will estimate it for you."),
        need_number="Please type just the number, for example 25 (or 'no' and I will estimate it).",
        ask_crop="Which crop? For example: {list}",
        bad_margin="The margin must be between 0 and 90, so I ignored it.",
        header_estimated="🌾 {crop} - you did not give a margin, so I estimated the costs for each country (shipping, plus {extra}% for fees, packing and the exporter).",
        market_est="{country}: {price:,.0f} USD/ton net - costs about {c:.0f}%{guess} ({year})",
        guess=", rough guess",
        header_given="🌾 {crop} - using your {m:g}% for shipping, fees and the exporter.",
        breakeven="Export to {country} beats local only if shipping, fees and the exporter take less than {be:.0f}% of its price.",
        rec_export="✅ Recommendation: EXPORT to {country} (on paper it pays more than selling in {origin}; confirm the real costs with an exporter first)",
        rec_local_small="✅ Recommendation: SELLING IN {origin} is your best option (the best export market pays only a little more, not enough to cover the risk). Exporting is optional: if you are able to, you can still sell to {country}.",
        rec_local_worse="✅ Recommendation: SELLING IN {origin} is your best option (after the costs, every export market pays less than local). Exporting is optional: if you are able to, you can still sell to {country}, but expect to earn less.",
        rec_unknown="ℹ️ Best export market: {country}. There is no {origin} price to compare with.",
        local="Local market ({origin}): {price:,.0f} USD/ton ({year})",
        market="{country}: {price:,.0f} USD/ton net ({year})",
        grew="{origin} grew {tonnes:,} tonnes of {crop} in {year}.",
        footer="Estimate only: latest yearly prices, not today's price. Net = destination price after taking out that share.",
        no_price="I do not have prices for {crop} yet, so I cannot recommend a market.",
        run_profit="(Run the profit cell first so the prices are loaded.)",
        buyers="Biggest buyers by volume: {list}.",
        no_data="I have no data for {crop}.",
    ),
    "ar": dict(
        you="أنت:", bye="مع السلامة!", kt="ألف طن",
        ready="جاهز! اكتب اسم المحصول، مثلاً: طماطم، أرز، بصل، تفاح.\n",
        ask_margin=("سؤال واحد: تعرف الهامش بتاعك؟ يعني كام % من السعر بيروح للشحن والرسوم والمصدّر. "
                    "اكتب الرقم (مثلاً 25) أو اكتب 'لا' وأنا هقدّره."),
        need_number="اكتب الرقم بس، مثلاً 25 (أو 'لا' وأنا هقدّره).",
        ask_crop="أنهي محصول؟ مثلاً: {list}",
        bad_margin="الهامش لازم يكون بين 0 و 90، فتجاهلته.",
        header_estimated="🌾 المحصول: {crop} - مقلتش الهامش، فقدّرت التكاليف لكل دولة (الشحن، وبعدين {extra}% للرسوم والتعبئة والمصدّر).",
        market_est="{country}: {price:,.0f} دولار/طن (صافي) - التكاليف حوالي {c:.0f}%{guess} ({year})",
        guess=" - تخمين عام",
        header_given="🌾 المحصول: {crop} - بستخدم رقمك: {m:g}% للشحن والرسوم والمصدّر.",
        breakeven="التصدير إلى {country} أحسن من المحلي بس لو الشحن والرسوم والمصدّر ياخدوا أقل من {be:.0f}% من سعره.",
        rec_export="✅ التوصية: صدّر إلى {country} (على الورق بيدفع أكتر من البيع في {origin}؛ أكّد التكاليف الحقيقية مع مُصدّر الأول)",
        rec_local_small="✅ التوصية: البيع في {origin} هو أفضل اختيار ليك (أفضل سوق للتصدير بيدفع أكتر شوية بس، مش كفاية لتغطية المخاطرة). التصدير اختياري: لو عندك الإمكانية، تقدر برضه تبيع في {country}.",
        rec_local_worse="✅ التوصية: البيع في {origin} هو أفضل اختيار ليك (بعد التكاليف، كل أسواق التصدير بتدفع أقل من المحلي). التصدير اختياري: لو عندك الإمكانية، تقدر برضه تبيع في {country}، بس غالباً هتكسب أقل.",
        rec_unknown="ℹ️ أفضل سوق للتصدير: {country}. مفيش سعر في {origin} للمقارنة.",
        local="السوق المحلي ({origin}): {price:,.0f} دولار/طن ({year})",
        market="{country}: {price:,.0f} دولار/طن (صافي) ({year})",
        grew="إنتاج {origin} من {crop}: {tonnes:,} طن ({year}).",
        footer="تقدير فقط: آخر أسعار سنوية متاحة، مش سعر النهارده. الصافي = سعر الدولة بعد خصم النسبة دي.",
        no_price="معنديش أسعار عن {crop} لسه، فمقدرش أرشح سوق.",
        run_profit="(شغّل خلية الأرباح الأول علشان الأسعار تتحمّل.)",
        buyers="أكبر الدول المستوردة بالكمية: {list}.",
        no_data="معنديش بيانات عن {crop}.",
    ),
}

GREETING_EN = """
🌱 Hello! I am Ardna, a chatbot for farmers.

I can help you with:

1. Crop prices in Egypt
2. Which countries buy your crop, and how much Egypt grows
3. The best market to sell to (an estimate)


Just type a crop name, for example:
tomatoes, rice, onions, apples

Type 'exit' to stop.
"""
GREETING_AR = """
🌱 أهلاً! أنا Ardna، شات بوت للمزارعين.

أقدر أساعدك في:

1. أسعار المحاصيل في مصر
2. أي الدول بتشتري محصولك، وكم بتزرع مصر
3. أفضل سوق للبيع (تقدير)


اكتب اسم المحصول، مثلاً:
طماطم، أرز، بصل، تفاح

اكتب 'خروج' لما تخلص.
"""


def build(crop, margin, lang, margin_bad=False):
    """margin = the farmer's own % or None (= Ardna estimates the costs per country)."""
    L = T[lang]
    cname = AR_CROP[crop] if lang == "ar" else crop.lower()
    origin = cn(ORIGIN, lang)
    lines = [L["bad_margin"]] if margin_bad else []
    d = decide(crop, margin)
    if d is None:
        lines.append(L["no_price"].format(crop=cname))
        if "world_prices" not in globals():
            lines.append(L["run_profit"])
        b = buyers(crop)
        if b:
            sep = "، " if lang == "ar" else ", "
            lines.append(L["buyers"].format(list=sep.join(f"{cn(k, lang)} ({v:,} {L['kt']})" for k, v in b)))
        elif "world_prices" in globals():
            lines.append(L["no_data"].format(crop=cname))
        return "\n".join(lines)
    best = d["markets"][0]
    shown = AR_CROP[crop] if lang == "ar" else crop
    lines.append(L["header_given"].format(crop=shown, m=margin) if margin is not None
                 else L["header_estimated"].format(crop=shown, extra=EXTRA_COSTS_PCT))
    pick = {"export": "rec_export", "local_small": "rec_local_small", "local_worse": "rec_local_worse",
            "unknown": "rec_unknown"}[d["verdict"]]
    lines.append(L[pick].format(country=cn(best["country"], lang), origin=origin, gain=d["gain_pct"] or 0))
    lines.append("")
    if d["local_price"]:
        lines.append(L["local"].format(origin=origin, price=d["local_price"], year=d["local_year"]))
    for mk in d["markets"]:
        country = cn(mk["country"], lang)
        if margin is None:
            guess = L["guess"] if mk["cost_basis"] == "general guess" else ""
            lines.append(L["market_est"].format(country=country, price=mk["net_usd_per_ton"], c=mk["cost_pct"],
                                                guess=guess, year=mk["year"]))
        else:
            lines.append(L["market"].format(country=country, price=mk["net_usd_per_ton"], year=mk["year"]))
    if d["breakeven_cost_pct"] is not None and d["breakeven_cost_pct"] > 0:
        lines.append(L["breakeven"].format(country=cn(best["country"], lang), be=d["breakeven_cost_pct"]))
    g = grew(crop)
    if g:
        lines.append(L["grew"].format(origin=origin, crop=cname, tonnes=g[0], year=g[1]))
    lines += ["", L["footer"]]
    return "\n".join(lines)


# ---------- Conversation memory ----------
last_crop, margin_now = None, None     # margin_now: None = Ardna estimates the costs; a number = the farmer's own
margin_known = False                   # True once the farmer answered the margin question (or wrote 'margin 20')

def understand(q):
    global last_crop, margin_now, margin_known
    mg = find_margin(q)
    if isinstance(mg, float):
        margin_now, margin_known = mg, True
    crop = find_crop(q)
    if not crop:                           # reuse the last crop only if he typed just a margin, like "هامش 30"
        rest = re.sub(r"margin|my|is|(?:ال)?هامش|بتاعي|[\d.%\W]", "", norm(q))
        crop = None if rest else last_crop
    if crop:
        last_crop = crop
    return crop, margin_now, mg == "bad"

def simple_answer(q, lang):
    crop, margin, bad = understand(q)
    if not crop:
        names = list(AR_CROP.values()) if lang == "ar" else list(CROPS)
        return T[lang]["ask_crop"].format(list=("، " if lang == "ar" else ", ").join(names))
    return build(crop, margin, lang, bad)


# ---------- Smart mode (optional): Claude phrases the answer. Needs an ANTHROPIC_API_KEY secret in Colab ----------
client = None
try:
    from google.colab import userdata
    key = userdata.get("ANTHROPIC_API_KEY")
except Exception:
    key = None
if key:
    try:
        import anthropic
    except ImportError:
        import subprocess, sys
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "anthropic"], check=True)
        import anthropic
    client = anthropic.Anthropic(api_key=key)

history = []

def smart_answer(q, lang):
    crop, margin, bad = understand(q)
    if crop:
        facts = decide(crop, margin) or {"crop": crop, "margin": margin, "prices": "not available",
                                          "biggest_buyers_by_volume_thousand_t": buyers(crop)}
        g = grew(crop)
        if g:
            facts["egypt_production_tonnes"], facts["production_year"] = g
    else:
        facts = {"known_crops": list(CROPS)}
    if bad:
        facts["margin_note"] = "The margin must be between 0 and 90, so it was ignored."
    facts.pop("gain_pct", None)          # never show a "% above local" figure
    system = ("You are Ardna, a helper for farmers. Give decisions, not analysis: the recommendation first, then the "
              "local price and the best export markets, in short simple words. Use ONLY the numbers in DATA. "
              "If something is missing, say you do not have it. Never invent prices, costs, buyers or dates. "
              "Prices are yearly averages in USD per ton. 'net' = destination price minus the costs (cost_pct). "
              "It is an estimate, not a guarantee. If margin_mode is 'estimated', say clearly that Ardna estimated the "
              "costs (cost_pct for each market; 'general guess' means no shipping estimate exists for that country) "
              "and that the farmer can give his own margin. Never calculate or mention percentage differences "
              "between prices. Answer in "
              + ("Egyptian-friendly simple Arabic" if lang == "ar" else "English") + "."
              + " If verdict starts with 'local', say first that selling in Egypt is the best option, then that "
              "exporting to the first market is optional if the farmer is able to; if verdict is 'local_worse', add that "
              "he should expect to earn less that way.")
    messages = history[-10:] + [{"role": "user", "content": "DATA: " + json.dumps(facts, ensure_ascii=False)
                                 + "\nQUESTION: " + q}]
    reply = client.messages.create(model="claude-haiku-5-5", max_tokens=800, system=system, messages=messages)
    text = "".join(b.text for b in reply.content if b.type == "text")
    history.extend([{"role": "user", "content": q}, {"role": "assistant", "content": text}])
    return text


# ---------- Chat ----------
def choose_language():
    print("Choose a language for the chat / اختر لغة المحادثة:\n  1) English\n  2) العربية")
    while True:
        a = norm(input("1 / 2: ")).strip()
        if a in EXIT_WORDS:
            return None
        if a in ("1", "en", "english", "e", "انجليزي", "انجليزيه", "الانجليزيه", "الانجليزي"):
            return "en"
        if a in ("2", "ar", "arabic", "عربي", "عربيه", "العربيه", "العربي"):
            return "ar"
        print("Please type 1 or 2 / اكتب 1 أو 2")

YES_WORDS = {"yes", "y", "yeah", "yep", "نعم", "ايوه", "ايوا", "اه"}

def ask_margin(lang):
    """Asks the farmer for his margin. A number = his own. 'no' or anything else = Ardna estimates it.
    Returns False if he typed an exit word."""
    global margin_now, margin_known
    L = T[lang]
    print("Ardna:", L["ask_margin"])
    for _ in range(2):
        a = norm(input(L["you"] + " ")).strip()
        if a in EXIT_WORDS:
            return False
        m = re.search(r"\d+(?:\.\d+)?", a)
        if m:
            if 0 <= float(m.group(0)) <= 90:
                margin_now, margin_known = float(m.group(0)), True
                return True
            print("Ardna:", L["bad_margin"])
            break
        if a in YES_WORDS:                       # he knows it but did not type the number
            print("Ardna:", L["need_number"])
            continue
        break
    margin_now, margin_known = None, True        # no margin given: Ardna estimates it
    return True

def chat():
    print(GREETING_EN)
    print(GREETING_AR)
    lang = choose_language()
    if lang is None:
        print("Goodbye! / مع السلامة!")
        return
    print(T[lang]["ready"].format(m=DEFAULT_MARGIN))
    while True:
        q = input(T[lang]["you"] + " ").strip()
        if norm(q) in EXIT_WORDS:
            print("Ardna: " + T[lang]["bye"])
            break
        if not q:
            continue
        if not margin_known and find_margin(q) is None and (find_crop(q) or last_crop):
            if not ask_margin(lang):             # asked once; he can always write 'margin 20' later
                print("Ardna: " + T[lang]["bye"])
                break
        try:
            answer = smart_answer(q, lang) if client else simple_answer(q, lang)
        except Exception as e:
            answer = f"(Smart mode failed: {type(e).__name__})\n" + simple_answer(q, lang)
        print("Ardna:", answer, "\n")

chat()
