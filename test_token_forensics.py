import json
import re
import unittest
import token_forensics as tf


def _mk_pubkey(seed):
    """Build a valid 32-byte Base58 pubkey dynamically in memory (no literal 32+ char Base58 in source)."""
    raw = bytes([((seed * 37 + idx * 13) % 254) + 1 for idx in range(32)])
    val = int.from_bytes(raw, "big")
    chars = []
    while val > 0:
        val, rem = divmod(val, 58)
        chars.append(tf.B58_ALPHABET[rem])
    return "".join(reversed(chars))


class TokenForensicsTests(unittest.TestCase):
    def test_base58_validation(self):
        good = _mk_pubkey(1)
        self.assertEqual(len(tf.decode_base58(good)), 32)
        with self.assertRaises(ValueError):
            tf.decode_base58("short")
        with self.assertRaises(ValueError):
            tf.decode_base58("0" * 34)  # '0' is excluded from Base58

    def test_clean_distributed_token_separates_lp_vault(self):
        mint = _mk_pubkey(10)
        lp_ta = _mk_pubkey(11)
        lp_owner = _mk_pubkey(12)
        amm_program = _mk_pubkey(99)
        holders = [(_mk_pubkey(20 + i), _mk_pubkey(40 + i)) for i in range(4)]
        funders = [_mk_pubkey(70 + i) for i in range(4)]
        now = 1_800_000_000

        def fake_rpc(method, params):
            if method == "getAccountInfo":
                return {
                    "value": {
                        "owner": _mk_pubkey(90),
                        "data": {
                            "program": "spl-token",
                            "parsed": {
                                "type": "mint",
                                "info": {
                                    "decimals": 6,
                                    "supply": "1000000000",
                                    "mintAuthority": None,
                                    "freezeAuthority": None,
                                },
                            },
                        },
                    }
                }
            if method == "getTokenLargestAccounts":
                vals = [{"address": lp_ta, "amount": "600000000"}]
                for ta, _ in holders:
                    vals.append({"address": ta, "amount": "40000000"})
                return {"value": vals}
            if method == "getMultipleAccounts":
                keys = params[0]
                if keys[0] == lp_ta:
                    out = [{"data": {"parsed": {"info": {"mint": mint, "owner": lp_owner}}}}]
                    for _, ow in holders:
                        out.append({"data": {"parsed": {"info": {"mint": mint, "owner": ow}}}})
                    return {"value": out}
                # Owner classification call
                out = []
                for k in keys:
                    if k == lp_owner:
                        out.append({"owner": amm_program, "executable": False, "data": ["AA==", "base64"]})
                    else:
                        out.append({"owner": tf.SYSTEM_PROGRAM, "executable": False, "data": ["", "base64"]})
                return {"value": out}
            if method == "getSignaturesForAddress":
                idx = [ow for _, ow in holders].index(params[0])
                return [
                    {"signature": f"sig_{idx}_{n}", "slot": 480_000_000 + idx * 100 + n, "blockTime": now - 900_000}
                    for n in range(20)
                ]
            if method == "getTransaction":
                sig = params[0]
                idx = int(sig.split("_")[1])
                ow = holders[idx][1]
                fd = funders[idx]
                return {
                    "slot": 480_000_000 + idx * 100,
                    "meta": {"fee": 5000, "preBalances": [10_000_000, 0], "postBalances": [4_995_000, 5_000_000]},
                    "transaction": {"message": {"accountKeys": [{"pubkey": fd}, {"pubkey": ow}]}},
                }
            raise AssertionError(f"Unexpected RPC method {method}")

        res = tf.inspect_token(mint, max_holders=4, request_fn=fake_rpc, now_ts=now)
        self.assertEqual(res["risk_level"], "low")
        self.assertEqual(res["signals"], [])
        self.assertEqual(res["distribution"]["program_or_lp_vault_pct"], 60.0)
        self.assertEqual(res["distribution"]["top5_eoa_supply_pct"], 16.0)
        self.assertEqual(res["distribution"]["fresh_wallet_count"], 0)
        # Ensure zero raw Base58 addresses leak into JSON report
        dumped = json.dumps(res)
        self.assertIsNone(re.search(r"(?<![A-Za-z0-9])[1-9A-HJ-NP-Za-km-z]{32,88}(?![A-Za-z0-9])", dumped))

    def test_bundled_sybil_token_flags_shared_funder_and_slot_cluster(self):
        mint = _mk_pubkey(101)
        master_funder = _mk_pubkey(202)
        holders = [(_mk_pubkey(110 + i), _mk_pubkey(130 + i)) for i in range(4)]
        now = 1_800_000_000

        def fake_rpc(method, params):
            if method == "getAccountInfo":
                return {
                    "value": {
                        "owner": _mk_pubkey(91),
                        "data": {
                            "program": "spl-token-2022",
                            "parsed": {
                                "type": "mint",
                                "info": {
                                    "decimals": 9,
                                    "supply": "1000000",
                                    "mintAuthority": None,
                                    "freezeAuthority": _mk_pubkey(203),
                                    "extensions": [{"extension": "permanentDelegate", "state": {}}],
                                },
                            },
                        },
                    }
                }
            if method == "getTokenLargestAccounts":
                return {"value": [{"address": ta, "amount": "150000"} for ta, _ in holders]}
            if method == "getMultipleAccounts":
                keys = params[0]
                if keys[0] == holders[0][0]:
                    return {"value": [{"data": {"parsed": {"info": {"mint": mint, "owner": ow}}}} for _, ow in holders]}
                return {
                    "value": [{"owner": tf.SYSTEM_PROGRAM, "executable": False, "data": ["", "base64"]} for _ in keys]
                }
            if method == "getSignaturesForAddress":
                idx = [ow for _, ow in holders].index(params[0])
                # Fresh wallets (only 2 txs, 1 hour old) entering in same/adjacent slot 500_000_000 + (0 or 1)
                return [
                    {"signature": f"bsig_{idx}", "slot": 500_000_000 + (idx % 2), "blockTime": now - 3600}
                ]
            if method == "getTransaction":
                idx = int(params[0].split("_")[1])
                ow = holders[idx][1]
                return {
                    "slot": 500_000_000 + (idx % 2),
                    "meta": {"fee": 5000, "preBalances": [50_000_000, 0], "postBalances": [39_995_000, 10_000_000]},
                    "transaction": {"message": {"accountKeys": [master_funder, ow]}},
                }
            raise AssertionError(method)

        res = tf.inspect_token(mint, max_holders=4, request_fn=fake_rpc, now_ts=now)
        self.assertEqual(res["risk_level"], "high")
        for flag in (
            "FREEZE_AUTHORITY_ACTIVE",
            "RISKY_TOKEN2022_EXTENSION",
            "HIGH_TOP10_CONCENTRATION",
            "HIGH_FRESH_WALLET_COHORT",
            "SHARED_UPSTREAM_FUNDER",
            "COORDINATED_SLOT_BUNDLE",
        ):
            self.assertIn(flag, res["signals"])
        self.assertEqual(res["forensics"]["shared_funder_clusters"][0]["wallet_count"], 4)
        self.assertEqual(res["forensics"]["coordinated_slot_bundles"][0]["wallet_count"], 4)
        dumped = json.dumps(res)
        self.assertIsNone(re.search(r"(?<![A-Za-z0-9])[1-9A-HJ-NP-Za-km-z]{32,88}(?![A-Za-z0-9])", dumped))

    def test_graceful_429_throttle(self):
        mint = _mk_pubkey(250)

        def throttled_rpc(method, params):
            raise tf.RpcThrottleError("HTTP 429 rate limit reached on RPC endpoint")

        res = tf.inspect_token(mint, request_fn=throttled_rpc)
        self.assertTrue(res["throttled"])
        self.assertIn("429", res["error"])


    def test_rank_and_batch_failures_do_not_produce_ratings(self):
        mint, account = _mk_pubkey(6), _mk_pubkey(7)
        mint_info = {"value": {"data": {"program": "spl-token", "parsed": {
            "type": "mint", "info": {"decimals": 6, "supply": "500"}}}}}
        ranked = {"value": [{"address": account, "amount": "100"}]}
        for response, method in [
            ([RuntimeError("private-marker")], "getTokenLargestAccounts"),
            ([{"value": []}], "getTokenLargestAccounts"),
            ([{"value": ranked["value"] * 2}], "getTokenLargestAccounts"),
            ([ranked, {"value": []}], "getMultipleAccounts"),
            ([ranked, {"value": [{"data": {"parsed": {"info": {
                "mint": account, "owner": account}}}}]}], "getMultipleAccounts"),
        ]:
            with self.subTest(method=method):
                replies = iter([mint_info] + response)

                def rpc(name, params):
                    result = next(replies)
                    if isinstance(result, Exception):
                        raise result
                    return result

                report = tf.inspect_token(mint, request_fn=rpc)
                self.assertEqual(report["rpc_method"], method)
                self.assertNotIn("risk_level", report)
                self.assertNotIn("private-marker", json.dumps(report))

    def test_empty_history_and_null_transaction_retries(self):
        from unittest.mock import Mock

        mint, account, owner = map(_mk_pubkey, (6, 7, 8))
        replies = [
            {"value": {"data": {"program": "spl-token", "parsed": {
                "type": "mint", "info": {"decimals": 6, "supply": "500"}}}}},
            {"value": [{"address": account, "amount": "100"}]},
            {"value": [{"data": {"parsed": {"info": {"mint": mint, "owner": owner}}}}]},
            {"value": [{"owner": tf.SYSTEM_PROGRAM, "data": ["", "base64"]}]},
            [{"signature": "sample", "slot": 42}],
        ]
        rpc = Mock(side_effect=replies[:-1] + [[], []])
        report = tf.inspect_token(mint, request_fn=rpc)
        self.assertEqual(rpc.call_count, 6)
        self.assertEqual(report["risk_level"], "unknown")
        self.assertEqual(report["distribution"]["holders_with_history"], 0)
        self.assertIsNone(report["distribution"]["fresh_wallet_pct"])
        self.assertIsNone(report["forensics"]["sampled_top_holders"][0]["fresh_wallet"])
        tx = {"transaction": {"message": {"accountKeys": [owner]}}, "meta": {}}
        for end in (tx, None):
            rpc = Mock(side_effect=replies + [None, end])
            report = tf.inspect_token(mint, request_fn=rpc)
            self.assertEqual(rpc.call_count, 7)
            self.assertEqual(rpc.call_args_list[-1], rpc.call_args_list[-2])
            if end is None:
                self.assertEqual(report["rpc_method"], "getTransaction")
                self.assertNotIn("risk_level", report)
            else:
                self.assertEqual(report["distribution"]["eoa_holders_inspected"], 1)
                self.assertNotIn("error", report)


if __name__ == "__main__":
    unittest.main()
