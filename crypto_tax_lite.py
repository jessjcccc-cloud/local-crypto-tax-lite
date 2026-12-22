#!/usr/bin/env python3
"""Local Crypto Tax Lite - offline FIFO realized PnL and holdings calculator.

Standard library only. Reads one CSV of spot trades and prints a FIFO report.
Free lite edition by Jess Dev Tools (MIT License).
"""
import argparse
import csv
import json
import sys
from collections import deque
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

VERSION = "1.0.0"
REQUIRED_COLUMNS = ("timestamp", "asset", "side", "quantity", "price_usd", "fee_usd")
BUY_SIDES = {"buy", "b"}
SELL_SIDES = {"sell", "s"}
CENT = Decimal("0.01")


class InputError(Exception):
    """Raised when the CSV cannot be read or a row is invalid."""


def parse_decimal(value, field, line_no):
    text = (value or "").strip().replace(",", "")
    if text == "":
        raise InputError("line %d: empty %s" % (line_no, field))
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise InputError("line %d: %s is not a number: %r" % (line_no, field, value))
    if not number.is_finite():
        raise InputError("line %d: %s is not a finite number" % (line_no, field))
    return number


def parse_timestamp(value, line_no):
    text = (value or "").strip()
    for candidate in (text, text.replace("Z", "+00:00")):
        try:
            return datetime.fromisoformat(candidate).replace(tzinfo=None)
        except ValueError:
            pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    raise InputError("line %d: unsupported timestamp %r" % (line_no, value))


def load_trades(path):
    """Read the CSV and return a chronologically sorted list of trade dicts."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise InputError("CSV file is empty")
            headers = [(h or "").strip().lower() for h in reader.fieldnames]
            missing = [c for c in REQUIRED_COLUMNS if c not in headers]
            if missing:
                raise InputError("missing column(s): %s (need %s)"
                                 % (", ".join(missing), ", ".join(REQUIRED_COLUMNS)))
            trades = []
            for raw in reader:
                line_no = reader.line_num
                values = list(raw.values())
                if not any(isinstance(v, str) and v.strip() for v in values):
                    continue
                row = {}
                for i, v in enumerate(values):
                    if i < len(headers):
                        row[headers[i]] = v if isinstance(v, str) else ""
                side_text = (row.get("side") or "").strip().lower()
                if side_text in BUY_SIDES:
                    side = "BUY"
                elif side_text in SELL_SIDES:
                    side = "SELL"
                else:
                    raise InputError("line %d: side must be BUY or SELL, got %r" % (line_no, row.get("side")))
                asset = (row.get("asset") or "").strip().upper()
                if not asset:
                    raise InputError("line %d: empty asset" % line_no)
                qty = parse_decimal(row.get("quantity"), "quantity", line_no)
                price = parse_decimal(row.get("price_usd"), "price_usd", line_no)
                fee_text = (row.get("fee_usd") or "").strip()
                fee = parse_decimal(fee_text, "fee_usd", line_no) if fee_text else Decimal(0)
                if qty <= 0:
                    raise InputError("line %d: quantity must be positive" % line_no)
                if price < 0 or fee < 0:
                    raise InputError("line %d: price_usd and fee_usd cannot be negative" % line_no)
                trades.append({
                    "line": line_no,
                    "time": (row.get("timestamp") or "").strip(),
                    "timestamp": parse_timestamp(row.get("timestamp"), line_no),
                    "asset": asset,
                    "side": side,
                    "quantity": qty,
                    "price": price,
                    "fee": fee,
                })
    except FileNotFoundError:
        raise InputError("file not found: %s" % path)
    except PermissionError:
        raise InputError("permission denied: %s" % path)
    except UnicodeDecodeError:
        raise InputError("file is not UTF-8 text: %s" % path)
    except csv.Error as exc:
        raise InputError("CSV parse error: %s" % exc)
    trades.sort(key=lambda t: (t["timestamp"], t["line"]))
    return trades


def compute_fifo(trades, asset_filter=None):
    """Run FIFO lot matching.

    Buy fee is added to the lot's cost basis. Sell fee reduces the proceeds.
    If a sell exceeds tracked holdings, only the matched part is counted and a
    warning is recorded.
    """
    lots = {}
    disposals = []
    warnings = []
    fees = {}
    if asset_filter:
        asset_filter = asset_filter.strip().upper()
        trades = [t for t in trades if t["asset"] == asset_filter]

    for t in trades:
        asset = t["asset"]
        book = lots.setdefault(asset, deque())
        fees[asset] = fees.get(asset, Decimal(0)) + t["fee"]
        if t["side"] == "BUY":
            book.append([t["quantity"], t["quantity"] * t["price"] + t["fee"]])
            continue

        remaining = t["quantity"]
        cost = Decimal(0)
        matched = Decimal(0)
        while remaining > 0 and book:
            lot = book[0]
            take = min(lot[0], remaining)
            lot_cost = lot[1] * take / lot[0]
            cost += lot_cost
            lot[0] -= take
            lot[1] -= lot_cost
            remaining -= take
            matched += take
            if lot[0] == 0:
                book.popleft()
        fee_part = t["fee"] * matched / t["quantity"]
        proceeds = matched * t["price"] - fee_part
        if remaining > 0:
            warnings.append(
                "%s: sell of %s %s on %s exceeds tracked holdings by %s; only %s matched "
                "(missing cost basis, e.g. coins deposited or transferred in?)"
                % (asset, plain(t["quantity"]), asset, t["time"], plain(remaining), plain(matched)))
        disposals.append({
            "time": t["time"],
            "asset": asset,
            "quantity": matched,
            "unmatched_quantity": remaining,
            "proceeds": proceeds,
            "cost_basis": cost,
            "fee": fee_part,
            "realized_pnl": proceeds - cost,
        })

    holdings = []
    for asset in sorted(lots):
        qty = sum((lot[0] for lot in lots[asset]), Decimal(0))
        basis = sum((lot[1] for lot in lots[asset]), Decimal(0))
        if qty > 0:
            holdings.append({
                "asset": asset,
                "quantity": qty,
                "cost_basis": basis,
                "avg_cost": basis / qty,
                "open_lots": sum(1 for lot in lots[asset] if lot[0] > 0),
            })

    def total(key, rows):
        return sum((r[key] for r in rows), Decimal(0))

    return {
        "method": "FIFO",
        "asset_filter": asset_filter,
        "trades_processed": len(trades),
        "disposals": disposals,
        "holdings": holdings,
        "warnings": warnings,
        "totals": {
            "proceeds": total("proceeds", disposals),
            "cost_basis": total("cost_basis", disposals),
            "realized_pnl": total("realized_pnl", disposals),
            "fees": sum(fees.values(), Decimal(0)),
            "holdings_cost_basis": total("cost_basis", holdings),
        },
    }


def plain(value):
    """Decimal -> compact string without exponent or trailing zeros."""
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "") else text


def money(value):
    q = value.quantize(CENT, rounding=ROUND_HALF_UP)
    if q == 0:
        q = abs(q)
    return "{:,.2f}".format(q)


def qty_str(value):
    text = plain(value.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP))
    sign = text.startswith("-")
    if sign:
        text = text[1:]
    frac = ""
    if "." in text:
        text, frac = text.split(".")
        frac = frac.rstrip("0")
        frac = "." + frac if frac else ""
    return ("-" if sign else "") + "{:,}".format(int(text)) + frac


def table(headers, rows, aligns):
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def fmt(row):
        cells = []
        for i, cell in enumerate(row):
            cells.append(cell.rjust(widths[i]) if aligns[i] == "r" else cell.ljust(widths[i]))
        return "  ".join(cells).rstrip()

    lines = [fmt(headers), "  ".join("-" * w for w in widths)]
    lines.extend(fmt(r) for r in rows)
    return lines


def render_report(result, source):
    line = "=" * 78
    out = [line,
           "  LOCAL CRYPTO TAX LITE v%s  -  FIFO Realized PnL & Holdings" % VERSION,
           line,
           "  Source : %s" % source]
    if result["asset_filter"]:
        out.append("  Asset  : %s (filter)" % result["asset_filter"])
    out.append("  Trades : %d   |   Method: FIFO   |   Offline, standard library only"
               % result["trades_processed"])
    out.append("")
    out.append("REALIZED DISPOSALS (FIFO)")
    if result["disposals"]:
        rows = [[d["time"], d["asset"], qty_str(d["quantity"]), money(d["proceeds"]),
                 money(d["cost_basis"]), money(d["realized_pnl"])] for d in result["disposals"]]
        out.extend("  " + l for l in table(
            ["Date", "Asset", "Qty Sold", "Proceeds $", "Cost Basis $", "Realized PnL $"],
            rows, "llrrrr"))
    else:
        out.append("  (no sells found)")
    out.append("")
    out.append("REMAINING HOLDINGS")
    if result["holdings"]:
        rows = [[h["asset"], qty_str(h["quantity"]), money(h["cost_basis"]), money(h["avg_cost"]),
                 str(h["open_lots"])] for h in result["holdings"]]
        out.extend("  " + l for l in table(
            ["Asset", "Quantity", "Cost Basis $", "Avg Cost $", "Lots"], rows, "lrrrr"))
    else:
        out.append("  (no open positions)")
    t = result["totals"]
    out.append("")
    out.append("TOTALS")
    for label, value in (("Total proceeds", t["proceeds"]),
                         ("Total cost basis (sold)", t["cost_basis"]),
                         ("Total realized PnL", t["realized_pnl"]),
                         ("Total fees paid", t["fees"]),
                         ("Holdings cost basis", t["holdings_cost_basis"])):
        out.append("  %-26s %14s" % (label, money(value)))
    if result["warnings"]:
        out.append("")
        out.append("WARNINGS")
        out.extend("  ! " + w for w in result["warnings"])
    out.append(line)
    return "\n".join(out)


def to_json(result):
    def conv(obj):
        if isinstance(obj, Decimal):
            return plain(obj)
        if isinstance(obj, dict):
            return {k: conv(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [conv(v) for v in obj]
        return obj
    return json.dumps(conv(result), indent=2)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="crypto_tax_lite.py",
        description="Offline FIFO realized PnL and holdings from a single crypto trade CSV.")
    parser.add_argument("--csv", required=True, help="path to the trade CSV")
    parser.add_argument("--asset", help="only process this asset, e.g. BTC")
    parser.add_argument("--json", action="store_true", help="print JSON instead of the table")
    parser.add_argument("--version", action="version", version="%(prog)s " + VERSION)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        trades = load_trades(args.csv)
    except InputError as exc:
        print("Error: %s" % exc, file=sys.stderr)
        return 2
    result = compute_fifo(trades, args.asset)
    if args.json:
        print(to_json(result))
    else:
        print(render_report(result, args.csv))
    return 0


if __name__ == "__main__":
    sys.exit(main())
