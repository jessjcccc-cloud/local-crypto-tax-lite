# Local Crypto Tax Lite

## Calculate Crypto FIFO Gains & Holdings Offline — Zero API Keys, Zero Cloud Uploads

Tired of rebuilding cost basis by hand in a spreadsheet, or uneasy about uploading your full
trade history to a cloud tax service? **Local Crypto Tax Lite** is a tiny, free command-line
tool that reads one CSV of spot trades and prints your **FIFO realized gains**, **fees** and
**remaining holdings with cost basis** — entirely on your own computer.

- 🔒 **100% local & private** — no network calls, no API keys, no accounts, no telemetry
- 📦 **Zero dependencies** — Python 3.8+ standard library only, nothing to `pip install`
- 🧮 **Exact `Decimal` math** — no floating-point drift; handles partial and multi-lot FIFO matching
- 💸 **Fee-aware** — buy fees are added to cost basis, sell fees are subtracted from proceeds
- ⚠️ **Safe on messy data** — a sell larger than tracked holdings prints a warning instead of crashing
- 🧾 **Script-friendly** — optional `--json` output for your own tooling

> This is the free, open-source lite edition from **Jess Dev Tools**. A paid Pro suite with
> multi-exchange import, FIFO & LIFO, Excel tax reports and an offline dashboard is linked at the bottom.

## Quick Start

```bash
git clone https://github.com/jessjcccc-cloud/local-crypto-tax-lite.git
cd local-crypto-tax-lite
python3 crypto_tax_lite.py --csv sample_data.csv
```

On Windows use `python` instead of `python3` if needed. No installation step is required.

### Usage

```bash
# Full FIFO report for every asset
python3 crypto_tax_lite.py --csv sample_data.csv

# Only one asset
python3 crypto_tax_lite.py --csv sample_data.csv --asset BTC

# Machine-readable JSON (e.g. pipe into jq or save to a file)
python3 crypto_tax_lite.py --csv sample_data.csv --json > fifo_result.json

# Help
python3 crypto_tax_lite.py --help
```

| Option | Description |
| --- | --- |
| `--csv PATH` | Trade CSV to read (required) |
| `--asset SYMBOL` | Only process this asset, e.g. `BTC` (case-insensitive) |
| `--json` | Print JSON instead of the terminal table |
| `--version` | Show version |

## Example Output

Real output of `python3 crypto_tax_lite.py --csv sample_data.csv`:

```text
==============================================================================
  LOCAL CRYPTO TAX LITE v1.0.0  -  FIFO Realized PnL & Holdings
==============================================================================
  Source : sample_data.csv
  Trades : 10   |   Method: FIFO   |   Offline, standard library only

REALIZED DISPOSALS (FIFO)
  Date                 Asset  Qty Sold  Proceeds $  Cost Basis $  Realized PnL $
  -------------------  -----  --------  ----------  ------------  --------------
  2026-01-08 13:20:00  BTC         0.6   42,578.70     37,668.83        4,909.87
  2026-01-19 09:40:00  SOL          15    2,068.96      2,176.09         -107.13
  2026-02-11 15:10:00  ETH         5.5   17,041.47     17,983.99         -942.52
  2026-03-27 17:25:00  SOL          25    3,748.13      3,626.81          121.31

REMAINING HOLDINGS
  Asset  Quantity  Cost Basis $  Avg Cost $  Lots
  -----  --------  ------------  ----------  ----
  BTC        0.45     30,315.15   67,367.01     2
  ETH         1.5      5,177.59    3,451.73     1

TOTALS
  Total proceeds                  65,437.26
  Total cost basis (sold)         61,455.72
  Total realized PnL               3,981.54
  Total fees paid                     81.58
  Holdings cost basis             35,492.74

WARNINGS
  ! SOL: sell of 30 SOL on 2026-03-27 17:25:00 exceeds tracked holdings by 5; only 25 matched (missing cost basis, e.g. coins deposited or transferred in?)
==============================================================================
```

The sample intentionally includes a SOL sell of 30 while only 25 SOL are tracked, to show the
oversell warning. Only the matched 25 SOL are counted in proceeds and realized PnL.

## CSV Format

One row per spot trade, UTF-8, comma-separated, with a header row:

```csv
timestamp,asset,side,quantity,price_usd,fee_usd
2025-11-03 09:15:00,BTC,BUY,0.50,62000.00,15.50
2026-01-08 13:20:00,BTC,SELL,0.60,71000.00,21.30
```

| Column | Meaning |
| --- | --- |
| `timestamp` | Trade time, e.g. `YYYY-MM-DD HH:MM:SS`, ISO-8601 or `YYYY-MM-DD`. Rows are sorted by time before matching. |
| `asset` | Coin symbol, e.g. `BTC`, `ETH`, `SOL` |
| `side` | `BUY` or `SELL` (`B`/`S` also accepted) |
| `quantity` | Amount of the asset traded (positive) |
| `price_usd` | Price per unit in USD |
| `fee_usd` | Fee for this trade in USD (may be empty = 0) |

All prices and fees must be in USD. If your exchange export uses different columns, rename or
map them to this layout first (a spreadsheet or a short script is enough).

### How the numbers are calculated

- **Buy:** lot cost = `quantity × price_usd + fee_usd`
- **Sell:** proceeds = `quantity × price_usd − fee_usd`; cost basis is taken from the oldest open lots first (FIFO)
- **Realized PnL** = proceeds − cost basis of the lots consumed
- **Holdings** = remaining quantity and remaining cost basis of open lots, per asset
- **Total fees paid** = sum of the `fee_usd` column for the processed trades

## Lite (Free) vs. Pro ($34)

| Feature | Lite (Free) | Pro — Local Crypto Portfolio, PnL & Tax Suite v1.0 ($34) |
| --- | :---: | :---: |
| Runs 100% locally, no API keys, no cloud upload | ✅ | ✅ |
| Import | Single CSV in the lite format (`timestamp,asset,side,quantity,price_usd,fee_usd`) | Auto-detects **Binance, OKX, Bybit, Coinbase** and generic CSVs; merges several files and removes duplicates from overlapping exports |
| Pair formats (`BTCUSDT`, `BTC-USDT`, `BTC/USD`) | — | ✅ |
| Cost-basis method | FIFO only | **FIFO & LIFO**, calculated side by side |
| Partial & multi-lot matching | ✅ | ✅ |
| Short-term / long-term split (365 days) with holding days | — | ✅ |
| Tax-year filter (earlier years replayed for correct cost basis) | — | ✅ |
| Fees | USD fee column | Quote-currency, base-currency and third-coin fees (BNB, OKB…) with USD equivalents and a fee breakdown |
| Holdings | Quantity, remaining cost basis, average cost | Holdings with average cost, **unrealized PnL** and allocation using your own `prices.csv` |
| Output | Terminal table or JSON | **4 main styled Excel sheets** in `crypto_pnl_tax_report.xlsx` (Summary, Realized Gains, Holdings, Fee Breakdown, plus Tax Lots, Trades, Warnings) |
| Visual dashboard | — | Single-file offline interactive `portfolio_dashboard.html` (PnL curve, allocation donut, searchable/filterable tables, FIFO/LIFO toggle) |
| Ease of use | Command line | Command line + numbered menu + one-click launchers for Windows and macOS/Linux (`run_windows.bat`, `run_mac_linux.sh`) |
| Price | Free (MIT) | $34 one-time |

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The suite checks hand-calculated FIFO results, partial and multi-lot consumption, fee handling,
remaining holdings and cost basis, oversell warnings, input errors, CLI execution and `--json` output.

## Upgrade to the Pro Suite

If you trade on several exchanges, need **LIFO** alongside FIFO, short/long-term classification,
a tax-year filter, unrealized PnL, or a ready-to-share **Excel tax report and offline dashboard**,
the Pro suite does all of that locally:

**➡️ [Local Crypto Portfolio, PnL & Tax Suite v1.0 — $34 on Shoppex](https://jess-dev-tools.myshoppex.io/product/local-crypto-portfolio-pnl-tax-suite-v1-0)**

- Instant download after checkout
- One-time $34 payment, no subscription
- Crypto checkout supported: **BTC / LTC / SOL / USDT — no KYC**

## Disclaimer

This tool performs calculations on the data you provide. It is **not tax, legal or accounting
advice**. Cost-basis rules differ by jurisdiction; review the results and consult a qualified tax
professional before filing.

## License

[MIT](LICENSE) © 2026 Jess Dev Tools
