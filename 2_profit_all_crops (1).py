# ARDNA - second cell: profit for ALL crops at once (works even if the first cell was not run)
import os
import numpy as np
import pandas as pd
from scipy.optimize import linprog

ORIGIN = globals().get("ORIGIN", "Egypt")
MARKETS = ["Saudi Arabia", "United Arab Emirates", "Libya", "Russian Federation",
           "Jordan", "Lebanon", "Algeria"]
# crop name: item name in the FAOSTAT Food Balances file (None = no demand data)
CROP_LIST = {"Tomatoes": "Tomatoes and products", "Potatoes": "Potatoes and products",
             "Onions": "Onions", "Garlic": None, "Peppers": None, "Eggplants": None,
             "Cucumbers": None, "Oranges": "Oranges, Mandarines",
             "Tangerines": "Oranges, Mandarines", "Lemons": None, "Grapes": None,
             "Mangoes": None, "Strawberries": None, "Dates": None, "Bananas": "Bananas",
             "Apples": "Apples and products", "Watermelons": None,
             "Sweet potatoes": "Sweet potatoes", "Wheat": "Wheat and products",
             "Rice": "Rice and products"}

# ---------- The farmer's details ----------
def match(text):
    t = str(text).strip().lower()
    for name, item in CROP_LIST.items():
        low = name.lower()
        if t in (low, low.rstrip("s"), low.rstrip("es"), str(item).lower()):
            return name
    return None

DEFAULT_TONS = 20          # used if quantity_tons is empty in the file
FARM_LOCATION = "Beheira"
HARVEST_DATE = "2027-03-01"
SHELF_LIFE_DAYS = 14       # used only if shelf_life_days is empty in markets.csv
QUALITY_FACTOR = 1.0       # 1.0 = price applies fully; 0.85 = lower grade
INLAND_COST = 0            # farm to market or port, USD per ton
WAIT_DAYS = 0              # days you keep the crop before sending it

NUMBERS = ["price_low", "price_likely", "price_high", "currency_per_usd", "fx_change_pct",
           "transport", "packaging", "storage_per_day", "fees", "duty_pct", "tax_pct",
           "insurance_pct", "spoilage_pct_per_day", "transit_days"]
COLS = ["crop", "country"] + NUMBERS + ["max_tons", "shelf_life_days", "export_allowed",
                                        "rules_checked_date", "quantity_tons"]

# ---------- Demand score for the chosen crop (same formula as the first cell) ----------
def demand_scores(item):
    data = globals().get("fb")
    if data is None or item is None:
        return {}
    t = data[data.Item == item].pivot_table(index=["Area", "Year"], columns="Element",
                                            values="Value").reset_index()
    need = {"Import quantity", "Export quantity", "Domestic supply quantity"}
    if t.empty or not need.issubset(t.columns):
        return {}
    last = t.Year.max()
    d = t[t.Year > last - 3].groupby("Area")[list(need)].mean()
    base = t[t.Year.between(2015, 2017)].groupby("Area")["Import quantity"].mean()
    imports, net = d["Import quantity"], d["Import quantity"] - d["Export quantity"]
    dependence = 100 * imports / d["Domestic supply quantity"].where(d["Domestic supply quantity"] > 0)
    growth = 100 * (imports / base.reindex(d.index).where(lambda x: x > 0) - 1)
    hub = dependence > 100
    biggest = max(net[(net.index != ORIGIN) & ~hub].max(), 1e-9)
    score = (0.5 * dependence.clip(0, 100).fillna(0) + 0.3 * (100 * net / biggest).clip(0, 100)
             + 0.2 * (50 + growth.fillna(0) / 2).clip(0, 100))
    score[net <= 0] = 0
    return score[~hub].to_dict()

# ---------- No upload needed ----------
# Profit is calculated only if markets_all_crops.csv is already in Colab's Files panel.
for old in ["result", "PROFIT_CROP"]:      # forget results from earlier runs
    globals().pop(old, None)
if os.path.exists("markets_all_crops.csv"):
    m = pd.read_csv("markets_all_crops.csv", encoding="utf-8-sig").reindex(columns=COLS)
else:
    m = pd.DataFrame(columns=COLS)

m["crop"] = m.crop.map(match)
m["country"] = m["country"].astype(str).str.strip()
numeric = NUMBERS + ["max_tons", "shelf_life_days", "quantity_tons"]
m[numeric] = m[numeric].apply(pd.to_numeric, errors="coerce")

rng = np.random.default_rng(0)
N = 10000
def calculate(part, scores, tons_to_sell):
    rows = []
    for _, c in part.iterrows():
        local = c.country == ORIGIN
        row = {"market": c.country, "demand": "Local" if local else "No data"}
        s = scores.get(c.country, np.nan)
        if not local and pd.notna(s):
            row["demand"] = "High" if s >= 65 else "Medium" if s >= 40 else "Low"
        shelf = c.shelf_life_days if pd.notna(c.shelf_life_days) else SHELF_LIFE_DAYS
        missing = [k for k in NUMBERS if pd.isna(c[k])]
        if missing:
            row["status"] = "Missing: " + ", ".join(missing[:3]) + ("..." if len(missing) > 3 else "")
        elif not c.price_low <= c.price_likely <= c.price_high:
            row["status"] = "Check prices: low, likely, high"
        elif not local and str(c.export_allowed).strip().lower() != "yes":
            row["status"] = "Export rules not confirmed"
        elif c.transit_days + WAIT_DAYS >= shelf:
            row["status"] = "Crop would not last the trip"
        else:
            row["status"] = "OK"
            # Monte Carlo: price, exchange rate, delay and spoilage all vary
            hi = max(c.price_high, c.price_low + 1e-9)
            price = rng.triangular(c.price_low, c.price_likely, hi, N) * QUALITY_FACTOR
            fx = c.currency_per_usd * np.maximum(0.5, rng.normal(1, c.fx_change_pct / 100, N))
            delay = 0 if local else rng.integers(0, 4, N)
            days = c.transit_days + WAIT_DAYS + delay
            spoil = np.clip(c.spoilage_pct_per_day / 100 * days * rng.uniform(0.5, 1.5, N), 0, 1)
            revenue = price / fx * (1 - spoil)
            cost = (c.transport + c.packaging + c.fees + INLAND_COST + c.storage_per_day * WAIT_DAYS
                    + revenue * (c.duty_pct + c.tax_pct + c.insurance_pct) / 100)
            profit = revenue - cost
            loss = 100 * (profit < 0).mean()
            row.update(price_usd=c.price_likely / c.currency_per_usd, revenue=revenue.mean() * tons_to_sell,
                       total_cost=cost.mean() * tons_to_sell, net_profit=profit.mean() * tons_to_sell,
                       worst=np.percentile(profit, 5) * tons_to_sell, best=np.percentile(profit, 95) * tons_to_sell,
                       loss_chance_pct=loss, risk="Low" if loss < 5 else "Medium" if loss < 25 else "High",
                       per_ton=profit.mean(), max_tons=c.max_tons, checked=c.rules_checked_date)
        rows.append(row)

    table = pd.DataFrame(rows)
    if "net_profit" in table:
        table = table.sort_values("net_profit", ascending=False, na_position="last")
    return table

all_results, all_tons, summary, not_ready = {}, {}, [], []
for crop, item in CROP_LIST.items():
    part = m[m.crop == crop]
    filled = part.dropna(subset=["price_likely"])
    if filled.empty:
        not_ready.append(crop)
        continue
    tons = filled.quantity_tons.dropna()
    tons = float(tons.iloc[0]) if len(tons) else DEFAULT_TONS
    table = calculate(filled, demand_scores(item), tons)
    all_results[crop], all_tons[crop] = table, tons
    print(f"\n===== {crop}: {tons:g} t =====")
    display(table.drop(columns=["per_ton", "max_tons"], errors="ignore").round(0))
    ok = table[table.status == "OK"].reset_index(drop=True)
    if ok.empty:
        print("No recommendation: see the 'status' column.")
        continue
    limits = [(0, tons if pd.isna(x) else x) for x in ok.max_tons]
    plan = linprog(-ok.per_ton, A_ub=[[1] * len(ok)], b_ub=[tons], bounds=limits)
    for market, t, per_ton in zip(ok.market, plan.x, ok.per_ton):
        if t > 0.01 and per_ton > 0:
            print(f"  Send {t:.1f} t to {market}: expected {t * per_ton:,.0f} USD")
    top = ok.iloc[0]
    summary.append({"crop": crop, "best_market": top.market, "expected_profit_usd": round(top.net_profit),
                    "bad_case": round(top.worst), "good_case": round(top.best)})

if summary:
    print("\n===== PROFIT SUMMARY =====")
    display(pd.DataFrame(summary).sort_values("expected_profit_usd", ascending=False))
else:
    print("Profit is not calculated: we have no shipping costs or selling prices yet.")

# ---------- Real data we already have: who buys each crop (from your file in cell 1) ----------
buyers, data = [], globals().get("fb")
for crop, item in CROP_LIST.items():
    top = []
    if data is not None and item is not None:
        t = data[data.Item == item].pivot_table(index=["Area", "Year"], columns="Element",
                                                values="Value").reset_index()
        if {"Import quantity", "Export quantity"}.issubset(t.columns):
            d = t[t.Year > t.Year.max() - 3].groupby("Area")[["Import quantity", "Export quantity"]].mean()
            net = (d["Import quantity"] - d["Export quantity"]).drop(ORIGIN, errors="ignore")
            top = list(net[net > 0].sort_values(ascending=False).head(3).index)
    buyers.append({"crop": crop, "biggest_buyers": ", ".join(top) or "no data in your file"})
print("\n===== WHO BUYS EACH CROP =====")
display(pd.DataFrame(buyers))

# the graphs in cell 3 show the crop chosen in cell 1 (or the first filled one)
PROFIT_CROP = match(globals().get("CROP", "Tomatoes"))
if PROFIT_CROP not in all_results:
    PROFIT_CROP = next(iter(all_results), None)
if PROFIT_CROP:
    result, QUANTITY_TONS = all_results[PROFIT_CROP], all_tons[PROFIT_CROP]
    print("Cell 3 profit graphs will show:", PROFIT_CROP)
print("These are estimates from your numbers, not a guarantee.")
