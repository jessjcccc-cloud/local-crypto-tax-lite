"""Tests for Local Crypto Tax Lite. Run: python3 -m unittest discover -s tests -v"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import crypto_tax_lite as lite  # noqa: E402

HEADER = "timestamp,asset,side,quantity,price_usd,fee_usd\n"


def D(x):
    return Decimal(str(x))


class CsvCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, body, name="trades.csv"):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        return path

    def run_cli(self, *args):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, os.path.join(ROOT, "crypto_tax_lite.py")] + list(args),
                              capture_output=True, text=True, env=env)


class TestFifo(CsvCase):
    def test_partial_and_multi_lot_matching(self):
        # Lot A: 1 BTC cost 1000+10 = 1010; Lot B: 1 BTC cost 1200+10 = 1210
        # Sell 1.5 @ 1500, fee 15 -> proceeds 2250-15 = 2235
        # Cost = 1010 + 0.5*1210 = 1615 ; PnL = 620
        path = self.write(HEADER +
                          "2026-01-01,BTC,BUY,1,1000,10\n"
                          "2026-01-02,BTC,BUY,1,1200,10\n"
                          "2026-01-03,BTC,SELL,1.5,1500,15\n")
        r = lite.compute_fifo(lite.load_trades(path))
        d = r["disposals"][0]
        self.assertEqual(d["proceeds"], D(2235))
        self.assertEqual(d["cost_basis"], D(1615))
        self.assertEqual(d["realized_pnl"], D(620))
        h = r["holdings"][0]
        self.assertEqual(h["quantity"], D("0.5"))
        self.assertEqual(h["cost_basis"], D(605))
        self.assertEqual(h["avg_cost"], D(1210))
        self.assertEqual(r["totals"]["fees"], D(35))

    def test_sample_data_hand_calculated(self):
        r = lite.compute_fifo(lite.load_trades(os.path.join(ROOT, "sample_data.csv")))
        pnls = [d["realized_pnl"].quantize(D("0.01")) for d in r["disposals"]]
        self.assertEqual(pnls, [D("4909.87"), D("-107.13"), D("-942.52"), D("121.31")])
        self.assertEqual(r["totals"]["realized_pnl"].quantize(D("0.01")), D("3981.54"))
        self.assertEqual(r["totals"]["fees"], D("81.58"))
        hold = {h["asset"]: h for h in r["holdings"]}
        self.assertEqual(set(hold), {"BTC", "ETH"})
        self.assertEqual(hold["BTC"]["quantity"], D("0.45"))
        self.assertEqual(hold["BTC"]["cost_basis"].quantize(D("0.01")), D("30315.15"))
        self.assertEqual(hold["ETH"]["quantity"], D("1.5"))
        self.assertEqual(hold["ETH"]["cost_basis"], D("5177.59"))
        self.assertEqual(len(r["warnings"]), 1)

    def test_buy_fee_in_cost_and_sell_fee_from_proceeds(self):
        path = self.write(HEADER +
                          "2026-01-01,ETH,BUY,2,100,4\n"     # cost 204
                          "2026-01-02,ETH,SELL,2,150,6\n")   # proceeds 294
        r = lite.compute_fifo(lite.load_trades(path))
        d = r["disposals"][0]
        self.assertEqual(d["cost_basis"], D(204))
        self.assertEqual(d["proceeds"], D(294))
        self.assertEqual(d["realized_pnl"], D(90))
        self.assertEqual(r["holdings"], [])

    def test_oversell_warns_and_prorates_fee(self):
        path = self.write(HEADER +
                          "2026-01-01,SOL,BUY,10,100,0\n"
                          "2026-01-02,SOL,SELL,15,120,3\n")
        r = lite.compute_fifo(lite.load_trades(path))
        d = r["disposals"][0]
        self.assertEqual(d["quantity"], D(10))
        self.assertEqual(d["unmatched_quantity"], D(5))
        self.assertEqual(d["fee"], D(2))               # 3 * 10/15
        self.assertEqual(d["realized_pnl"], D(198))    # 1200 - 2 - 1000
        self.assertEqual(len(r["warnings"]), 1)
        self.assertIn("exceeds tracked holdings", r["warnings"][0])
        self.assertEqual(r["holdings"], [])

    def test_sell_with_no_holdings(self):
        path = self.write(HEADER + "2026-01-02,SOL,sell,5,120,1\n")
        r = lite.compute_fifo(lite.load_trades(path))
        self.assertEqual(r["disposals"][0]["realized_pnl"], D(0))
        self.assertEqual(len(r["warnings"]), 1)

    def test_unsorted_rows_are_processed_chronologically(self):
        path = self.write(HEADER +
                          "2026-01-03,BTC,SELL,1,1500,0\n"
                          "2026-01-01,BTC,BUY,1,1000,0\n")
        r = lite.compute_fifo(lite.load_trades(path))
        self.assertEqual(r["disposals"][0]["realized_pnl"], D(500))
        self.assertEqual(r["warnings"], [])

    def test_asset_filter(self):
        trades = lite.load_trades(os.path.join(ROOT, "sample_data.csv"))
        r = lite.compute_fifo(trades, "eth")
        self.assertEqual(r["trades_processed"], 3)
        self.assertEqual([d["asset"] for d in r["disposals"]], ["ETH"])
        self.assertEqual(r["totals"]["fees"], D("20.11"))

    def test_assets_are_independent(self):
        path = self.write(HEADER +
                          "2026-01-01,BTC,BUY,1,1000,0\n"
                          "2026-01-02,ETH,SELL,1,100,0\n")
        r = lite.compute_fifo(lite.load_trades(path))
        self.assertEqual(r["disposals"][0]["unmatched_quantity"], D(1))
        self.assertEqual(r["holdings"][0]["asset"], "BTC")


class TestInputErrors(CsvCase):
    def test_missing_column(self):
        path = self.write("timestamp,asset,side,quantity\n2026-01-01,BTC,BUY,1\n")
        with self.assertRaises(lite.InputError):
            lite.load_trades(path)

    def test_bad_number_and_side(self):
        with self.assertRaises(lite.InputError):
            lite.load_trades(self.write(HEADER + "2026-01-01,BTC,BUY,abc,1,0\n"))
        with self.assertRaises(lite.InputError):
            lite.load_trades(self.write(HEADER + "2026-01-01,BTC,HOLD,1,1,0\n", "b.csv"))

    def test_missing_file_cli(self):
        p = self.run_cli("--csv", os.path.join(self.tmp.name, "nope.csv"))
        self.assertEqual(p.returncode, 2)
        self.assertIn("file not found", p.stderr)


class TestCli(CsvCase):
    def test_cli_report(self):
        p = self.run_cli("--csv", os.path.join(ROOT, "sample_data.csv"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("LOCAL CRYPTO TAX LITE", p.stdout)
        self.assertIn("Total realized PnL", p.stdout)
        self.assertIn("3,981.54", p.stdout)
        self.assertIn("WARNINGS", p.stdout)

    def test_cli_json(self):
        p = self.run_cli("--csv", os.path.join(ROOT, "sample_data.csv"), "--asset", "BTC", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        data = json.loads(p.stdout)
        self.assertEqual(data["asset_filter"], "BTC")
        self.assertEqual(data["method"], "FIFO")
        self.assertEqual(D(data["disposals"][0]["realized_pnl"]).quantize(D("0.01")), D("4909.87"))
        self.assertEqual(D(data["holdings"][0]["quantity"]), D("0.45"))

    def test_stdlib_only(self):
        with open(os.path.join(ROOT, "crypto_tax_lite.py"), encoding="utf-8") as fh:
            src = fh.read()
        for banned in ("pandas", "openpyxl", "requests", "numpy"):
            self.assertNotIn("import " + banned, src)


if __name__ == "__main__":
    unittest.main()
