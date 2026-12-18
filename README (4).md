# Ardna

A helper for farmers in Egypt. It estimates which market may pay best for a crop, and has a chatbot in English and Arabic.

> All numbers are **estimates** from old yearly FAOSTAT prices and published shipping estimates. They are not quotes or guarantees. Check with an exporter before sending anything.

## Files

| File | What it does |
|---|---|
| `1_demand_score.py` | Demand score per country (needs the FAOSTAT Food Balances CSV) |
| `2_profit_all_crops.py` | Profit from your own numbers in `markets_all_crops.csv` (optional) |
| `3_shipping_best_market.py` | Downloads FAOSTAT prices, estimates shipping, finds the best market for each crop |
| `4_graphs.py` | Graphs (optional: `wfp_food_prices_egy.csv`, `production.csv`) |
| `5_chatbot.py` | Chatbot, English and العربية |

## How to run (Google Colab)

Upload the files to Colab, then run them in this order in one notebook. The `-i` is needed so the files share variables.

```
%run -i 1_demand_score.py
%run -i 2_profit_all_crops.py
%run -i 3_shipping_best_market.py
%run -i 4_graphs.py
%run -i 5_chatbot.py
```

## Secret (optional)

- `ANTHROPIC_API_KEY` : in Colab Secrets (key icon on the left, turn on "Notebook access"), for the chatbot's smart mode.

Never write keys inside the code or commit them to GitHub.

## Data you download yourself
- FAOSTAT Food Balances CSV (file 1 asks you to upload it)
- Prices and trade zip files are downloaded by file 3
