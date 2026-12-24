import unittest
from rpc_cost import compare_providers


class RpcCostTests(unittest.TestCase):
    def test_credit_multipliers_and_ranking(self):
        # 15M standard + 5M history + 1M getBlock = 21M calls, 45 RPS, no stream
        res = compare_providers(15_000_000, 5_000_000, 1_000_000, 45, "none")
        by_name = {p["provider"]: p for p in res["providers"]}
        # SwiftNodes: flat $49 under 70 RPS
        self.assertEqual(by_name["SwiftNodes"]["monthly_total"], 49.0)
        # Solana Tracker: 15M*1 + 5M*1 + 1M*2 = 22M credits -> Developer €39 + 2M*€2.34 = €43.68
        self.assertEqual(by_name["Solana Tracker"]["billed_units"], 22_000_000)
        self.assertEqual(by_name["Solana Tracker"]["monthly_total"], 43.68)
        # Helius: 15M*1 + 5M*1 + 1M*1 = 21M credits -> Developer $49 + 11M*$5 = $104
        self.assertEqual(by_name["Helius"]["billed_units"], 21_000_000)
        self.assertEqual(by_name["Helius"]["monthly_total"], 104.0)
        # QuickNode: 20M*30 + 1M*30 = 630M credits -> Accelerate $249 + 180M*$0.58 = $353.40
        self.assertEqual(by_name["QuickNode"]["billed_units"], 630_000_000)
        self.assertEqual(by_name["QuickNode"]["monthly_total"], 353.4)
        # GetBlock: Limitless $150 beats Shared Advanced $199 at <=50 RPS
        self.assertEqual(by_name["GetBlock"]["monthly_total"], 150.0)
        self.assertIsNone(res["split_stack"])

    def test_100m_overage_stress_and_split_stack(self):
        # 80M standard + 15M history + 5M getBlock = 100M calls, 45 RPS, Yellowstone gRPC required
        res = compare_providers(80_000_000, 15_000_000, 5_000_000, 45, "yellowstone_grpc", method_peak_rps=10)
        by_name = {p["provider"]: p for p in res["providers"]}
        self.assertFalse(by_name["SwiftNodes"]["supported"])
        # QuickNode: 95M*30 + 5M*30 = 3,000M credits -> Business $999 + 1,000M*$0.50 = $1,499
        self.assertEqual(by_name["QuickNode"]["monthly_total"], 1499.0)
        # Helius: 80M*1 + 15M*1 + 5M*1 = 100M credits -> Business $499
        self.assertEqual(by_name["Helius"]["billed_units"], 100_000_000)
        self.assertEqual(by_name["Helius"]["monthly_total"], 499.0)
        # Split stack: SwiftNodes Starter $49 + Tracker €200 Yellowstone = $265
        split = res["split_stack"]
        self.assertIsNotNone(split)
        self.assertEqual(split["rest_leg"]["provider"], "SwiftNodes")
        self.assertEqual(split["combined_usd_equiv"], 265.0)
        self.assertGreater(split["savings_vs_best_single_usd"], 50.0)

    def test_methods_and_included_stream(self):
        for method, weights in [("getBlock", (2,1,30)), ("getProgramAccounts",(10,10,30)), ("getAsset",(1,10,60))]:
            plans = compare_providers(1,0,1,250,"yellowstone_grpc",heavy_method=method,method_peak_rps=10)["providers"]
            by = {p["provider"]:p for p in plans}
            self.assertEqual(tuple(by[n]["billed_units"]-base for n,base in zip(("Solana Tracker","Helius","QuickNode"),(1,1,30))), weights)
            self.assertEqual(by["Solana Tracker"]["monthly_total"],399)
            self.assertEqual(by["Solana Tracker"]["stream_addon"],0)
        self.assertRaises(ValueError,compare_providers,heavy_method="other")

    def test_validation(self):
        self.assertRaises(ValueError, compare_providers, -1, 0, 0, 10, "none")
        self.assertRaises(ValueError, compare_providers, 10_000_000, 0, 0, 1, "none")
        self.assertRaises(ValueError, compare_providers, 1, 0, 0, 10, "invalid_mode")

    def test_limits_and_quotes(self):
        def plan(rps, provider):
            return next(p for p in compare_providers(0, 0, 250020, rps)["providers"] if p["provider"] == provider)
        for rps, price in [(30,39),(31,129),(50,129),(51,399),(100,399),(101,799),(200,799),(201,None)]:
            self.assertEqual(plan(rps, "Solana Tracker").get("monthly_total"), price)
        for rps, price in [(150,89),(151,149),(300,149),(301,249),(600,249),(601,None)]:
            self.assertEqual(plan(rps, "SwiftNodes").get("monthly_total"), price)

    def test_stream_compatibility_and_uncertainty(self):
        from rpc_cost import estimate_getblock
        self.assertFalse(estimate_getblock(1,0,0,5,"yellowstone_grpc",True)["supported"])
        self.assertFalse(estimate_getblock(1,0,0,5,"shred_stream",False)["supported"])
        self.assertEqual(estimate_getblock(10000000,0,0,45,"shred_stream",True)["monthly_total"],350)
        self.assertTrue(compare_providers()["method_peak_required"])
        self.assertIsNone(compare_providers(stream_mode="yellowstone_grpc")["split_stack"])
        self.assertIsNone(compare_providers(stream_mode="yellowstone_grpc",method_peak_rps=5)["split_stack"])
        for bad in (-1,0,46,True,float("nan")):
            self.assertRaises(ValueError,compare_providers,method_peak_rps=bad)
