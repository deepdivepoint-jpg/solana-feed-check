import unittest
from rpc_cost import compare_providers


class RpcCostTests(unittest.TestCase):
    def test_credit_multipliers_and_ranking(self):
        # 15M standard + 5M history + 1M heavy (GPA/DAS) = 21M calls, 45 RPS, no stream
        res = compare_providers(15_000_000, 5_000_000, 1_000_000, 45, "none")
        by_name = {p["provider"]: p for p in res["providers"]}
        # SwiftNodes: flat $49 under 70 RPS
        self.assertEqual(by_name["SwiftNodes"]["monthly_total"], 49.0)
        # Solana Tracker: 15M*1 + 5M*1 + 1M*2 = 22M credits -> Developer €39 + 2M*€2.34 = €43.68
        self.assertEqual(by_name["Solana Tracker"]["billed_units"], 22_000_000)
        self.assertEqual(by_name["Solana Tracker"]["monthly_total"], 43.68)
        # Helius: 15M*1 + 5M*1 + 1M*10 = 30M credits -> Developer $49 + 20M*$5 = $149
        self.assertEqual(by_name["Helius"]["billed_units"], 30_000_000)
        self.assertEqual(by_name["Helius"]["monthly_total"], 149.0)
        # QuickNode: 20M*30 + 1M*60 = 660M credits -> Accelerate $249 + 210M*$0.58 = $370.80
        self.assertEqual(by_name["QuickNode"]["billed_units"], 660_000_000)
        self.assertEqual(by_name["QuickNode"]["monthly_total"], 370.8)
        # GetBlock: Limitless $150 beats Shared Advanced $199 at <=50 RPS
        self.assertEqual(by_name["GetBlock"]["monthly_total"], 150.0)
        self.assertIsNone(res["split_stack"])

    def test_100m_overage_stress_and_split_stack(self):
        # 80M standard + 15M history + 5M heavy (GPA/DAS) = 100M calls, 45 RPS, Yellowstone gRPC required
        res = compare_providers(80_000_000, 15_000_000, 5_000_000, 45, "yellowstone_grpc")
        by_name = {p["provider"]: p for p in res["providers"]}
        self.assertFalse(by_name["SwiftNodes"]["supported"])
        # QuickNode: 95M*30 + 5M*60 = 3,150M credits -> Business $999 + 1,150M*$0.50 = $1,574
        self.assertEqual(by_name["QuickNode"]["monthly_total"], 1574.0)
        # Helius: 80M*1 + 15M*1 + 5M*10 = 145M credits -> Business $499 + 45M*$5 = $724
        self.assertEqual(by_name["Helius"]["billed_units"], 145_000_000)
        self.assertEqual(by_name["Helius"]["monthly_total"], 724.0)
        # Split stack: SwiftNodes Starter $49 + GetBlock $200 stream = $249 (< single-vendor GetBlock $350 / ST €329)
        split = res["split_stack"]
        self.assertIsNotNone(split)
        self.assertEqual(split["rest_leg"]["provider"], "SwiftNodes")
        self.assertEqual(split["combined_usd_equiv"], 249.0)
        self.assertGreater(split["savings_vs_best_single_usd"], 50.0)

    def test_validation(self):
        self.assertRaises(ValueError, compare_providers, -1, 0, 0, 10, "none")
        self.assertRaises(ValueError, compare_providers, 10_000_000, 0, 0, 1, "none")
        self.assertRaises(ValueError, compare_providers, 1, 0, 0, 10, "invalid_mode")
