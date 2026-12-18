# ARDNA - first cell: finds which countries need your crop (demand score)
# Run this cell FIRST, then run the second cell.
import io
import numpy as np
import pandas as pd
from google.colab import files

# ---------- Settings (change these) ----------
CROP = "Tomatoes and products"   # exact item name from the FAOSTAT Food Balances file
ORIGIN = "Egypt"                 # where the farmer is
WEIGHT_DEPENDENCE = 0.5          # share of the score from import dependence
WEIGHT_VOLUME = 0.3              # share of the score from the size of imports
WEIGHT_TREND = 0.2               # share of the score from growth in imports

# ---------- Upload the FAOSTAT Food Balances CSV ----------
print("Upload the FAOSTAT Food Balances CSV file (the one with Import quantity and Export quantity).")
up = files.upload()
if not up:
    raise SystemExit("No file uploaded. Run this cell again and choose the Food Balances CSV.")
fb = pd.read_csv(io.BytesIO(list(up.values())[0]), encoding="utf-8-sig")

needed = {"Area", "Item", "Element", "Year", "Value"}
if not needed.issubset(fb.columns):
    raise SystemExit("This does not look like a FAOSTAT file. Missing columns: " + ", ".join(sorted(needed - set(fb.columns))))
items = sorted(fb["Item"].unique())
if CROP not in items:
    raise SystemExit(f"'{CROP}' is not in this file. Items available: {items}")

# ---------- Numbers per country (1000 tonnes) ----------
ELEMENTS = {"Production": "production", "Import quantity": "imports",
            "Export quantity": "exports", "Domestic supply quantity": "supply"}
t = fb[(fb["Item"] == CROP) & fb["Element"].isin(ELEMENTS)]
w = t.pivot_table(index=["Area", "Year"], columns="Element", values="Value").reset_index()
w = w.rename(columns=ELEMENTS)
lacking = [v for v in ELEMENTS.values() if v not in w.columns]
if lacking:
    raise SystemExit("The file has no data for: " + ", ".join(lacking) + ". Download Production, Import, Export and Domestic supply.")

last = int(w["Year"].max())
recent = w[w["Year"] > last - 3].groupby("Area")[["production", "imports", "exports", "supply"]].mean()
base = w[(w["Year"] >= 2015) & (w["Year"] <= 2017)].groupby("Area")["imports"].mean().rename("imports_base")
d = recent.join(base)

d["net_imports_kt"] = d["imports"] - d["exports"]
d["import_dependence_pct"] = 100 * d["imports"] / d["supply"].where(d["supply"] > 0)
growth = 100 * (d["imports"] / d["imports_base"].where(d["imports_base"] > 0) - 1)
d["import_growth_pct"] = growth.replace([np.inf, -np.inf], np.nan)
d["hub"] = d["import_dependence_pct"] > 100      # re-exporters: percentages are misleading

# ---------- Demand score, 0 to 100 ----------
real = d[(d.index != ORIGIN) & (~d["hub"])]
biggest = max(real["net_imports_kt"].max(), 1e-9)
dependence = d["import_dependence_pct"].clip(0, 100).fillna(0)
volume = (100 * d["net_imports_kt"] / biggest).clip(0, 100)
trend = (50 + d["import_growth_pct"].fillna(0) / 2).clip(0, 100)   # no growth = 50
d["score"] = WEIGHT_DEPENDENCE * dependence + WEIGHT_VOLUME * volume + WEIGHT_TREND * trend
d.loc[d["net_imports_kt"] <= 0, "score"] = 0     # net exporters do not need your crop
d.loc[d["hub"], "score"] = np.nan                # hubs: use volume, no score

d["note"] = ""
d.loc[d["hub"], "note"] = "re-export hub: no score, check real buyers"
d.loc[d["net_imports_kt"] <= 0, "note"] = "net exporter: competitor, not a buyer"

# r is used by the second cell: one row per country, columns Area and score
r = (d.drop(index=[ORIGIN], errors="ignore").reset_index()
       [["Area", "score", "imports", "net_imports_kt", "import_dependence_pct", "import_growth_pct", "note"]]
       .sort_values("score", ascending=False, na_position="last").reset_index(drop=True))

print(f"\nDemand for {CROP}, average of {last - 2}-{last}. Quantities in 1000 tonnes. {ORIGIN} is the origin.")
print("Score: High 65+, Medium 40-64, Low below 40.")
display(r.round(1))
print("Note: FAOSTAT is annual and can lag by a year or more. 'Products' items include processed goods.")
