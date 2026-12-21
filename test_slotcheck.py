import json
import unittest
from unittest.mock import Mock
from slotcheck import compare

BLOCK = dict(blockhash="same", signatures=["example-a", "example-b"])


class Slots(unittest.TestCase):
    def test_match_without_identifiers(self):
        other = dict(BLOCK, signatures=BLOCK["signatures"][::-1])
        result = compare(10, Mock(side_effect=[("ok", BLOCK), ("ok", other)]))
        self.assertEqual(result["comparison"], "match")
        self.assertNotIn("example", json.dumps(result))
        self.assertNotIn("same", json.dumps(result))

    def test_separate_mismatch_from_no_evidence(self):
        for other in (
            dict(BLOCK, blockhash="different"),
            dict(BLOCK, signatures=["example-a"]),
        ):
            result = compare(9, Mock(side_effect=[("ok", BLOCK), ("ok", other)]))
            self.assertIn("different", result["comparison"])
        for st in ("HTTP 429", "null", "-32001", "ok"):
            request = Mock(side_effect=[(st, None), ("ok", BLOCK)])
            self.assertEqual(compare(9, request)["comparison"], "inconclusive")
            self.assertEqual(request.call_count, 2)

    def test_retry_once_and_only_on_version_error(self):
        f = Mock(side_effect=[("-32015", None), ("ok", BLOCK), ("ok", BLOCK)])
        self.assertEqual(compare(10, f)["comparison"], "match")
        self.assertEqual(
            [c.args[2][1]["maxSupportedTransactionVersion"] for c in f.call_args_list],
            [0, 1, 0],
        )
        for call in f.call_args_list:
            self.assertEqual(call.args[1], "getBlock")
            self.assertEqual(call.args[2][1]["commitment"], "finalized")
