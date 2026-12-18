# ARDNA - profit cell: cheapest shipping and best market for ALL crops.
# Run after cell 2, BEFORE the graphs and the chatbot.
import os, zipfile
import pandas as pd
import requests
from google.colab import files

if "CROP_LIST" not in globals():
    raise SystemExit("Run the second cell before this one.")
BASE = "https://bulks-faostat.fao.org/production/"
COUNTRIES = [ORIGIN] + MARKETS
# names used in the FAOSTAT price and trade files
ITEMS = {c: c for c in CROP_LIST}
ITEMS.update({
    "Onions": "Onions and shallots, dry (excluding dehydrated)", "Garlic": "Green garlic",
    "Peppers": "Chillies and peppers, green (Capsicum spp. and Pimenta spp.)",
    "Eggplants": "Eggplants (aubergines)", "Cucumbers": "Cucumbers and gherkins",
    "Tangerines": "Tangerines, mandarins, clementines", "Lemons": "Lemons and limes",
    "Mangoes": "Mangoes, guavas and mangosteens"})
BACK = {v: k for k, v in ITEMS.items()}

def load(name):
    if not os.path.exists(name):
        print("Downloading", name, "- this can take several minutes")
        with requests.get(BASE + name, stream=True, timeout=600) as web:
            web.raise_for_status()
            with open(name + ".part", "wb") as f:
                for chunk in web.iter_content(1 << 20):
                    f.write(chunk)
        os.replace(name + ".part", name)
    with zipfile.ZipFile(name) as z:
        inside = next(n for n in z.namelist() if n.endswith("(Normalized).csv"))
        with z.open(inside) as f:
            parts = [c[c.Area.isin(COUNTRIES) & c.Item.isin(BACK) & (c.Year >= 2019)]
                     for c in pd.read_csv(f, chunksize=200_000, low_memory=False)]
    d = pd.concat(parts).dropna(subset=["Value"])
    d["crop"] = d.Item.map(BACK)
    return d

tables = []
try:
    p = load("Prices_E_All_Data_(Normalized).zip")
    p = p[p.Element == "Producer Price (USD/tonne)"]
    if "Months" in p.columns:
        p = p[p.Months == "Annual value"]
    p = p.sort_values("Year").groupby(["crop", "Area"]).tail(1)
    tables.append(p.assign(kind="farm price", usd_per_ton=p.Value))
except Exception as e:
    print("Farm prices failed:", e)
try:
    t = load("Trade_CropsLivestock_E_All_Data_(Normalized).zip")
    t = t[t.Element.isin(["Import quantity", "Import value"])]
    wide = t.pivot_table(index=["crop", "Area", "Year"], columns="Element", values="Value").dropna()
    wide = wide[wide["Import quantity"] >= 100]      # tiny trade gives strange prices
    wide["usd_per_ton"] = 1000 * wide["Import value"] / wide["Import quantity"]   # value is in 1000 USD
    last = wide.reset_index().sort_values("Year").groupby(["crop", "Area"]).tail(1)
    tables.append(last.assign(kind="average import price"))
except Exception as e:
    print("Import prices failed:", e)

if not tables:
    raise SystemExit("Nothing downloaded. Send me a picture of the message above.")
world_prices = pd.concat(tables)[["crop", "Area", "kind", "Year", "usd_per_ton"]].rename(
    columns={"Area": "country", "Year": "year"}).round(0).sort_values(["crop", "kind", "country"])
world_prices.to_csv("crop_prices_all.csv", index=False)
display(world_prices.pivot_table(index="crop", columns=["kind", "country"], values="usd_per_ton").T)
print("Crops with data:", world_prices.crop.nunique(), "of", len(CROP_LIST))
print("These are OLD yearly averages, not today's price, and do not include your shipping costs.")

# ---------- Shipping: PUBLISHED online estimates (searched Dec 2026), not quotes ----------
# USD per 40ft container (truck: per truck), low and high, ordinary "dry" rate unless reefer=True
ROUTES = {
    "Saudi Arabia": [("refrigerated truck", 1500, 3000, True), ("sea", 600, 2300, False)],   # seagateexpress, ocean-rate
    "United Arab Emirates": [("sea", 700, 2300, False)],                                     # moverdb, ocean-rate
    "Jordan": [("sea", 1000, 3900, False)],                                                  # moverdb, globy
    "Libya": [("sea", 2695, 2695, True)],                                                    # live-freight
    "Germany": [("sea", 1400, 3000, True)],                                                  # seagateexpress
}
# Maersk listed an emergency charge of 3,800 USD per reefer for the Strait of Hormuz disruption
SURCHARGE_HIGH = {"United Arab Emirates": 3800}
LOAD_TONS = 20             # ASSUMED tons in one container or truck
REEFER = (1.4, 1.8)        # refrigerated costs 40% to 80% more than dry (seagateexpress)
DRY_CROPS = ["Wheat", "Rice"]
TONS = 20

def shipping(country, crop):
    """Cheapest route: returns (name, low, high) in USD per ton."""
    options = []
    for mode, low, high, is_reefer in ROUTES[country]:
        if not is_reefer and crop not in DRY_CROPS:
            low, high = low * REEFER[0], high * REEFER[1]
        high += SURCHARGE_HIGH.get(country, 0)
        options.append((mode, low / LOAD_TONS, high / LOAD_TONS))
    return min(options, key=lambda o: o[1] + o[2])

price = world_prices.set_index(["crop", "country", "kind"]).usd_per_ton.to_dict()
all_results, all_tons, summary, skipped = {}, {}, [], []
for crop in CROP_LIST:
    rows = []
    home = price.get((crop, ORIGIN, "farm price"))
    if home:
        rows.append({"market": ORIGIN, "status": "OK", "route": "local", "revenue": home * TONS,
                     "total_cost": 0, "net_profit": home * TONS, "worst": home * TONS, "best": home * TONS})
    for country in ROUTES:
        sell = price.get((crop, country, "average import price"))
        if sell:
            mode, low, high = shipping(country, crop)
            mid = (low + high) / 2
            rows.append({"market": country, "status": "OK", "route": mode, "revenue": sell * TONS,
                         "total_cost": mid * TONS, "net_profit": (sell - mid) * TONS,
                         "worst": (sell - high) * TONS, "best": (sell - low) * TONS})
    if not rows:
        skipped.append(crop)
        continue
    table = pd.DataFrame(rows).sort_values("net_profit", ascending=False)
    all_results[crop], all_tons[crop] = table, TONS
    top = table.iloc[0]
    summary.append({"crop": crop, "best_market": top.market, "route": top.route,
                    "shipping_usd": round(top.total_cost), "left_after_shipping_usd": round(top.net_profit),
                    "extra_vs_egypt_usd": round(top.net_profit - home * TONS) if home else "no Egypt price"})

print(f"\n===== BEST MARKET FOR EACH CROP ({TONS} t) - ESTIMATE =====")
display(pd.DataFrame(summary))
if skipped:
    print("No price found for:", ", ".join(skipped))
print("NOT included: import tax, packaging, port and other fees, spoilage, road transport inside Egypt.")
print("So real profit will be LOWER. Check with an exporter before sending anything.")

# let the graphs (cell 3) and the chatbot use these results
PROFIT_CROP = next((c for c in all_results if globals().get("CROP", "").startswith(c)), next(iter(all_results), None))
if PROFIT_CROP:
    result, QUANTITY_TONS = all_results[PROFIT_CROP], TONS
