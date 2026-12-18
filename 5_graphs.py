# ARDNA - graphs for ALL crops. Run it after cells 1, 2 and the profit cell.
import glob
import io
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from google.colab import files

if not {"fb", "CROP_LIST"}.issubset(globals()):
    raise SystemExit("Run cells 1 and 2 before this one.")
GREEN, RED, BLUE = "#2e7d32", "#c62828", "#1565c0"

# files for the Egypt graphs: found in Colab first, then asked for ONE AT A TIME
prices = production = None
up = {}                      # the chatbot reuses these files

def take(name, content):
    global prices, production
    try:
        df = pd.read_csv(io.BytesIO(content), encoding="utf-8-sig", low_memory=False)
    except Exception:
        return
    if "commodity" in df.columns:
        prices, up["prices"] = df, content
    elif "Element" in df.columns and "Area harvested" in set(df["Element"]):
        production, up["production"] = df, content

for name in sorted(glob.glob("*.csv")):        # files you uploaded earlier
    with open(name, "rb") as f:
        take(name, f.read())

while prices is None or production is None:
    wanted = "wfp_food_prices_egy.csv" if prices is None else "production.csv"
    print(f"Choose this file: {wanted}   (or press Cancel to skip)")
    new = files.upload()
    if not new:
        break
    for name, content in new.items():
        take(name, content)
print("Prices:", "OK" if prices is not None else "missing",
      "| Production:", "OK" if production is not None else "missing")

def grid(n, title):
    rows = int(np.ceil(n / 4))
    fig, axes = plt.subplots(rows, 4, figsize=(18, 3.2 * rows), squeeze=False)
    for ax in axes.flat[n:]:
        ax.axis("off")
    fig.suptitle(title, fontsize=15)
    return fig, axes.flat

# 1) Who buys each crop
tables = {}
for crop, item in CROP_LIST.items():
    t = fb[fb.Item == item].pivot_table(index=["Area", "Year"], columns="Element", values="Value").reset_index()
    if {"Import quantity", "Export quantity"}.issubset(t.columns):
        tables[crop] = t
if tables:
    fig, axes = grid(len(tables), "Biggest net buyers of each crop (1000 tonnes, last 3 years)")
    for ax, (crop, t) in zip(axes, tables.items()):
        m = t[t.Year > t.Year.max() - 3].groupby("Area")[["Import quantity", "Export quantity"]].mean()
        net = (m["Import quantity"] - m["Export quantity"]).drop(ORIGIN, errors="ignore")
        top = net[net > 0].sort_values().tail(5)
        ax.barh(top.index, top.values, color=GREEN)
        ax.set_title(crop)
    fig.tight_layout()
    plt.show()

# 2) Egypt production of each crop
NAMES = {c: c for c in CROP_LIST}
NAMES.update({"Onions": "Onions and shallots, dry (excluding dehydrated)", "Garlic": "Green garlic",
              "Peppers": "Chillies and peppers, green (Capsicum spp. and Pimenta spp.)",
              "Eggplants": "Eggplants (aubergines)", "Cucumbers": "Cucumbers and gherkins",
              "Tangerines": "Tangerines, mandarins, clementines", "Lemons": "Lemons and limes",
              "Mangoes": "Mangoes, guavas and mangosteens"})
if production is not None:
    fig, axes = grid(len(CROP_LIST), f"How much {ORIGIN} grows (million tonnes)")
    for ax, crop in zip(axes, CROP_LIST):
        s = production[(production.Area == ORIGIN) & (production.Item == NAMES[crop])
                       & (production.Element == "Production")].set_index("Year").Value.dropna().sort_index()
        ax.set_title(crop)
        if len(s):
            ax.plot(s.index, s.values / 1e6, "o-", color=BLUE)
            ax.set_ylim(bottom=0)
        else:
            ax.text(0.5, 0.5, "no data", ha="center", transform=ax.transAxes)
    fig.tight_layout()
    plt.show()

# 3) Egypt shop prices of each crop
if prices is not None:
    wfp = {"Cucumbers": "Cucumbers (medium sized)"}
    series = {}
    for crop in CROP_LIST:
        p = prices[(prices.commodity == wfp.get(crop, crop)) & (prices.unit == "KG")].copy()
        if len(p):
            p["date"] = pd.to_datetime(p.date)
            market = p.groupby("market").date.max().idxmax()      # never mix two markets
            series[crop] = p[p.market == market].set_index("date").price.sort_index()
    if series:
        fig, axes = grid(len(series), "Shop price in Egypt (EGP per kg). Check the years: some are old")
        for ax, (crop, s) in zip(axes, series.items()):
            ax.plot(s.index, s.values, color=BLUE)
            ax.set_title(f"{crop} (until {s.index[-1]:%Y-%m})")
            ax.tick_params(axis="x", rotation=45)
        fig.tight_layout()
        plt.show()
    print("No price in the file for:", ", ".join(c for c in CROP_LIST if c not in series))

# 4) Best market for each crop, from the profit cell
rows = []
for crop, table in globals().get("all_results", {}).items():
    ok = table[table.status == "OK"]
    export = ok[ok.market != ORIGIN].sort_values("net_profit", ascending=False)
    if len(export):
        rows.append((crop, export.iloc[0]))
if rows:
    rows.sort(key=lambda x: x[1].net_profit)
    labels = [f"{crop} -> {r.market}" for crop, r in rows]
    values = np.array([r.net_profit for _, r in rows])
    error = [np.maximum(values - [r.worst for _, r in rows], 0),
             np.maximum([r.best for _, r in rows] - values, 0)]
    plt.figure(figsize=(11, 0.45 * len(rows) + 2))
    plt.barh(labels, values, xerr=error, capsize=3, color=np.where(values > 0, GREEN, RED))
    plt.title("Best export market per crop: money left after main shipping only (ESTIMATE)")
    plt.xlabel("USD. Tax, packaging, fees and spoilage are NOT taken out")
    plt.tight_layout()
    plt.show()
else:
    print("No money graph: the profit cell has no export prices. Did it show 'failed'?")
