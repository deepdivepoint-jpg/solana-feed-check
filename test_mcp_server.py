import io
import json
import unittest
from unittest.mock import patch
import mcp_server


class McpServerTests(unittest.TestCase):
    def test_initialize_and_list_tools(self):
        init = mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2024-11-05"},
            }
        )
        self.assertEqual(init["result"]["serverInfo"]["name"], "solana-feed-check")
        self.assertIsNone(
            mcp_server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"})
        )
        listed = mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {t["name"] for t in listed["result"]["tools"]}
        self.assertEqual(
            names,
            {
                "estimate_solana_rpc_costs",
                "diagnose_solana_rpc_response",
                "check_yellowstone_replay_window",
                "estimate_price_polling_budget",
                "probe_public_solana_slot",
                "inspect_solana_token_forensics",
            },
        )

    def test_estimate_peaks_and_compatible_streams(self):
        estimate = lambda **params: mcp_server.call_tool("estimate_solana_rpc_costs", params)
        self.assertTrue(estimate()["method_peak_required"])
        rates = estimate(peak_rps=45, method_peak_rps=31, stream_mode="yellowstone_grpc")
        by = {p["provider"]: p for p in rates["providers"]}
        self.assertEqual(by["Solana Tracker"]["method_rps_limit"], 50)
        self.assertFalse(by["GetBlock"]["supported"])
        self.assertEqual(rates["workload"]["method_peak_rps"], 31)
        self.assertRaises(ValueError, estimate, method_peak_rps=46)

    def test_tool_calls_and_redaction(self):
        diag = mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "diagnose_solana_rpc_response",
                    "arguments": {
                        "first_response": '{"error":{"code":-32015,"message":"leak_token_xyz"}}',
                        "second_response": '{"result":{"slot":100,"version":1,"meta":{"err":null}}}',
                    },
                },
            }
        )
        self.assertFalse(diag["result"]["isError"])
        text = diag["result"]["content"][0]["text"]
        self.assertNotIn("leak_token_xyz", text)
        self.assertIn("Version mismatch likely", text)

        cost = mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "estimate_solana_rpc_costs",
                    "arguments": {"standard_calls": 10000000, "history_calls": 0, "heavy_calls": 0, "peak_rps": 25},
                },
            }
        )
        parsed = json.loads(cost["result"]["content"][0]["text"])
        self.assertEqual(parsed["workload"]["total_calls"], 10000000)

        bad = mcp_server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "check_yellowstone_replay_window",
                    "arguments": {"checkpoint_slot": 200, "head_slot": 100},
                },
            }
        )
        self.assertTrue(bad["result"]["isError"])

    def test_stdio_newline_and_content_length_framing(self):
        # 1. Newline-delimited JSON-RPC
        req_line = json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}).encode() + b"\n"
        out = io.BytesIO()
        mcp_server.serve_stdio(io.BytesIO(req_line), out)
        resp = json.loads(out.getvalue().decode().strip())
        self.assertEqual(resp, {"jsonrpc": "2.0", "id": 10, "result": {}})

        # 2. Content-Length header framing
        body = json.dumps({"jsonrpc": "2.0", "id": 11, "method": "ping"}).encode()
        framed = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body
        out2 = io.BytesIO()
        mcp_server.serve_stdio(io.BytesIO(framed), out2)
        raw2 = out2.getvalue()
        self.assertTrue(raw2.startswith(b"Content-Length:"))
        payload2 = json.loads(raw2.split(b"\r\n\r\n", 1)[1].decode())
        self.assertEqual(payload2["id"], 11)

    def test_slot_probe_mocked(self):
        with patch("slotcheck.compare", return_value={"slot": 42, "comparison": "match"}):
            res = mcp_server.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 12,
                    "method": "tools/call",
                    "params": {"name": "probe_public_solana_slot", "arguments": {"slot": 42}},
                }
            )
            self.assertIn('"match"', res["result"]["content"][0]["text"])

    def test_token_forensics_mocked(self):
        with patch(
            "token_forensics.inspect_token",
            return_value={"mint_id": "id_1234567890", "risk_level": "low", "signals": []},
        ):
            res = mcp_server.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 13,
                    "method": "tools/call",
                    "params": {
                        "name": "inspect_solana_token_forensics",
                        "arguments": {"mint": "1" * 32, "max_holders": 5},
                    },
                }
            )
            self.assertFalse(res["result"]["isError"])
            self.assertIn('"risk_level": "low"', res["result"]["content"][0]["text"])

    def test_forensics_rpc_errors_keep_stdio_alive(self):
        from urllib.error import HTTPError

        mint = "1" * 32
        url = "https://example.invalid/private-marker"
        args = {"mint": mint, "rpc_url": url}
        frames = [
            ("tools/call", {"name": "inspect_solana_token_forensics", "arguments": args}),
            ("tools/call", {"name": "estimate_price_polling_budget",
                            "arguments": {"tokens": 101, "refresh_seconds": 60}}),
        ]
        stream = b"".join(json.dumps(dict(jsonrpc="2.0", id=i, method=m, params=p)).encode() + b"\n"
                          for i, (m, p) in enumerate(frames, 1))
        cases = [
            (HTTPError(url, 403, url, {}, None), "403", False),
            (HTTPError(url, 429, url, {}, None), "429", True),
            (TimeoutError(url), "RPC", False),
            (b'{"error":{"code":-32601,"message":"private-marker"}}', "-32601", False),
            (b'{"error":{"code":-32005}}', "RPC", True),
            (b'{"error":{"code":"private-marker"}}', "RPC", False),
            (b'invalid json', "RPC", False),
            (b'{}', "RPC", False),
        ]
        for failure, expected, throttled in cases:
            with self.subTest(expected=expected), patch("urllib.request.urlopen") as http:
                http.side_effect = [io.BytesIO(failure) if isinstance(failure, bytes) else failure]
                out = io.BytesIO()
                mcp_server.serve_stdio(io.BytesIO(stream), out)
                self.assertEqual(http.call_count, 1)
                self.assertEqual(http.call_args.args[0].full_url, url)
                self.assertNotIn(b"private-marker", out.getvalue())
                self.assertNotIn(mint.encode(), out.getvalue())
                failed, next_call = map(json.loads, out.getvalue().splitlines())
                self.assertEqual([failed["id"], next_call["id"]], [1, 2])
                self.assertTrue(failed["result"]["isError"])
                report = json.loads(failed["result"]["content"][0]["text"])
                self.assertIn(expected, report["error"])
                self.assertEqual(report["rpc_method"], "getAccountInfo")
                self.assertIs(report["throttled"], throttled)
                self.assertNotIn("risk_level", report)
                self.assertFalse(next_call["result"]["isError"])
                self.assertEqual(json.loads(next_call["result"]["content"][0]["text"])["batched_requests"], 86400)

    def test_unexpected_runtime_error_redacted(self):
        req = {"jsonrpc": "2.0", "method": "tools/call", "id": 23,
               "params": {"name": "inspect_solana_token_forensics", "arguments": {"mint": "1" * 32}}}
        with patch("token_forensics.inspect_token", side_effect=RuntimeError("private-marker")):
            result = mcp_server.handle_message(req)["result"]
        self.assertTrue(result["isError"])
        self.assertNotIn("private-marker", json.dumps(result))
