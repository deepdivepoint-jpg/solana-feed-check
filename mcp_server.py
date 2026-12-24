"""Zero-dependency Model Context Protocol (MCP) stdio server for Solana RPC & feed diagnostics.

Compatible with Claude Code, Claude Desktop, Cursor, and Windsurf.
Python 3.9+ standard library only. No API keys, wallets, referral codes, or telemetry.
"""

import json
import sys
from feedcheck import budget, replay
from rpc_cost import STREAM_MODES, compare_providers
import slotcheck
import token_forensics

SERVER_INFO = {
    "name": "solana-feed-check",
    "version": "0.4.4",
}
DEFAULT_PROTOCOL_VERSION = "2024-11-05"

NOTES = {
    "version": (
        "Version mismatch (-32015)",
        "The RPC rejected the transaction or block under the requested maxSupportedTransactionVersion ceiling (common since Solana Transaction V1 activation in Sept 2026).",
        "Confirm your decoder handles version 1 transactions, then retry with maxSupportedTransactionVersion: 1 at the same commitment.",
    ),
    "missing": (
        "Transaction status unknown (null)",
        "A null getTransaction reply cannot alone distinguish an unconfirmed transaction, wrong cluster, or pruned node history.",
        "Verify cluster and signature, call getSignatureStatuses with searchTransactionHistory: true, and compare a second archive endpoint.",
    ),
    "limit": (
        "Request throttled (HTTP 429)",
        "HTTP 429 indicates an RPS, method-bucket, or concurrency limit. It says nothing about on-chain execution.",
        "Respect Retry-After, back off with jitter, check method-specific rate buckets (such as DAS or getBlock), and cache duplicate reads.",
    ),
    "history": (
        "Block outside local history (-32001)",
        "The endpoint pruned this block from local ledger storage.",
        "Check getFirstAvailableBlock and query an archive-capable RPC endpoint for your oldest required slot.",
    ),
    "gap": (
        "Block unavailable (-32004 / -32007 / -32009)",
        "Cannot alone distinguish a skipped leader slot from missing or delayed block data.",
        "Inspect neighboring finalized slots and cross-check on a second endpoint before inferring data loss.",
    ),
    "fail": (
        "On-chain execution failed (meta.err)",
        "The transaction was found on-chain with a non-null meta.err.",
        "Inspect program logs and the failing instruction index locally. Switching RPC providers cannot fix an execution error.",
    ),
    "ok": (
        "Execution succeeded",
        "The RPC returned transaction metadata with meta.err: null.",
        "Verify requested commitment (confirmed vs finalized) before treating state as irreversible.",
    ),
    "block": (
        "Block returned",
        "The RPC returned block data.",
        "Check whether your target signature appears in the block and inspect its meta.err.",
    ),
    "partial": (
        "Execution status unknown",
        "Transaction data was returned without a usable meta.err field.",
        "Request full transaction metadata before assuming success.",
    ),
    "unknown": (
        "Unrecognized response",
        "Input is not a recognized getTransaction/getBlock JSON reply, null, HTTP 429, or standard Solana RPC error code.",
        "Pass redacted JSON-RPC output or error codes (-32015, -32001, 429).",
    ),
    "invalid": (
        "Invalid input",
        "Response is empty, malformed JSON, or ambiguous (both result and error keys present).",
        "Provide valid JSON with double quotes or an error code string such as 'HTTP 429' or '-32015'.",
    ),
}


def _parse_reply(raw):
    if not isinstance(raw, str):
        raw = json.dumps(raw)
    s = raw.strip()
    if not s or len(s) >= 524_288:
        return {"k": "invalid", "tag": "Check input"}
    try:
        v = json.loads(s)
    except ValueError:
        if s.upper().startswith("HTTP") and "429" in s:
            v = 429
        else:
            return {"k": "invalid", "tag": "Invalid JSON"}
    is_obj = isinstance(v, dict)
    if is_obj and "error" in v and "result" in v:
        return {"k": "invalid", "tag": "Ambiguous"}
    code = None
    if isinstance(v, int) and not isinstance(v, bool):
        code = str(v)
    elif is_obj:
        err = v.get("error")
        raw_code = err.get("code") if isinstance(err, dict) else v.get("code", v.get("status"))
        if isinstance(raw_code, (int, str)) and not isinstance(raw_code, bool):
            code = str(raw_code)
    code_map = {
        "-32015": "version",
        "-32001": "history",
        "-32004": "gap",
        "-32007": "gap",
        "-32009": "gap",
        "429": "limit",
    }
    if code in code_map:
        return {"k": code_map[code], "tag": code}
    r = v["result"] if (is_obj and "result" in v) else v
    if r is None:
        return {"k": "missing", "tag": "null"}
    if isinstance(r, dict) and (
        "blockhash" in r
        or "blockHeight" in r
        or isinstance(r.get("signatures"), list)
        or isinstance(r.get("transactions"), list)
    ):
        return {"k": "block", "tag": "Block", "hash": r.get("blockhash")}
    if isinstance(r, dict) and ("meta" in r or "transaction" in r):
        meta = r.get("meta")
        if not isinstance(meta, dict) or "err" not in meta:
            k = "partial"
        elif meta["err"] is None:
            k = "ok"
        else:
            k = "fail"
        tx = r.get("transaction") if isinstance(r.get("transaction"), dict) else {}
        sigs = tx.get("signatures") if isinstance(tx.get("signatures"), list) else []
        return {
            "k": k,
            "tag": "Success" if k == "ok" else "Failed" if k == "fail" else "No status",
            "slot": r.get("slot"),
            "sig": sigs[0] if sigs else None,
            "v": r.get("version"),
        }
    return {"k": "unknown", "tag": "Unsupported"}


def diagnose_rpc(first_response, second_response=None):
    """Classify one or two redacted Solana RPC replies without leaking raw payloads."""
    a = _parse_reply(first_response)
    b = _parse_reply(second_response) if second_response not in (None, "") else None
    good = lambda x: x["k"] in ("ok", "fail", "partial", "block")

    if b is None:
        title, why, next_step = NOTES[a["k"]]
        tags = [a["tag"]]
    elif a["k"] in ("invalid", "unknown") or b["k"] in ("invalid", "unknown"):
        bad_key = "invalid" if "invalid" in (a["k"], b["k"]) else "unknown"
        title, why, next_step = NOTES[bad_key]
        tags = [a["tag"], b["tag"]]
    elif any(
        a.get(k) is not None and b.get(k) is not None and a.get(k) != b.get(k)
        for k in ("slot", "sig", "hash")
    ) or (good(a) and good(b) and ((a["k"] == "block") != (b["k"] == "block"))):
        title = "Responses differ"
        why = "The two replies carry different identifiers or response types."
        next_step = "Match cluster, RPC method, signature or slot, and commitment before comparing."
        tags = [a["tag"], b["tag"]]
    elif good(a) and good(b):
        if a["k"] == b["k"]:
            title, why, next_step = NOTES[a["k"]]
        else:
            title = "Check both responses"
            why = "Execution metadata differs across the two replies."
            next_step = "Compare the original signature, cluster, commitment, and full metadata locally."
        tags = [a["tag"], b["tag"]]
    elif not good(a) and not good(b):
        if a["k"] == b["k"]:
            title, why, next_step = NOTES[a["k"]]
        else:
            title = "Two issues detected"
            why = f"{NOTES[a['k']][0]} / {NOTES[b['k']][0]}."
            next_step = f"{NOTES[a['k']][2]} {NOTES[b['k']][2]}"
        tags = [a["tag"], b["tag"]]
    else:
        e, r = (b, a) if good(a) else (a, b)
        fail = r["k"] == "fail"
        state = (
            " The returned transaction failed on-chain."
            if fail
            else " The returned transaction has no execution error."
            if r["k"] == "ok"
            else " Execution remains unknown."
            if r["k"] == "partial"
            else ""
        )
        if e["k"] == "version" and r["k"] != "block":
            ver_note = f" for version {r['v']}" if isinstance(r.get("v"), int) else ""
            title = "Found, but execution failed" if fail else "Version mismatch likely"
            why = f"One reply rejected the transaction version. The other returned data{ver_note}.{state}"
            next_step = (
                NOTES["fail"][2]
                if fail
                else "Confirm your SDK decoder supports the returned transaction version before raising maxSupportedTransactionVersion."
            )
        elif e["k"] == "limit":
            title = "Throttle and execution failure" if fail else "One request was throttled"
            why = (
                "The transaction returned on one read failed, while the other request hit HTTP 429."
                if fail
                else NOTES["limit"][1] + state
            )
            next_step = NOTES["fail"][2] if fail else NOTES["limit"][2]
        else:
            title = "Data available on one read"
            why = "One endpoint returned data while the other did not. Compare history retention and finality timing." + state
            next_step = NOTES["fail"][2] if fail else NOTES[e["k"]][2]
        tags = [a["tag"], b["tag"]]

    return {
        "classification": title,
        "observed_tags": tags,
        "explanation": why,
        "next_check": next_step,
    }


TOOLS = [
    {
        "name": "estimate_solana_rpc_costs",
        "description": "Compare monthly Solana JSON-RPC and Yellowstone gRPC / Shred stream bills across SwiftNodes, Solana Tracker, GetBlock, Helius, and QuickNode, including credit multipliers (e.g. QuickNode 30x, Helius 10x archival/DAS), overage risks, and compatible stream options. Supply method_peak_rps for mixed workloads.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "standard_calls": {
                    "type": "integer",
                    "minimum": 0,
                    "default": 15000000,
                    "description": "Monthly standard JSON-RPC calls (getAccountInfo, getBalance, getSlot, sendTransaction).",
                },
                "history_calls": {
                    "type": "integer",
                    "minimum": 0,
                    "default": 5000000,
                    "description": "Monthly historical transaction calls (getTransaction, getSignaturesForAddress).",
                },
                "heavy_method": {
                    "type": "string", "enum": ["getBlock", "getProgramAccounts", "getAsset"],
                    "default": "getBlock", "description": "Select one method for the heavy call count."
                },
                "heavy_calls": {
                    "type": "integer",
                    "minimum": 0,
                    "default": 1000000,
                    "description": "Monthly heavy or indexed calls (getBlock, getProgramAccounts, DAS API).",
                },
                "peak_rps": {
                    "type": "number",
                    "minimum": 0,
                    "default": 45,
                    "description": "Peak requests per second required.",
                },
                "method_peak_rps": {
                    "type": "number", "minimum": 0, "maximum": 100000,
                    "description": "Peak selected-method RPS within total peak. Provide for mixed traffic to rank plans."
                },
                "stream_mode": {
                    "type": "string",
                    "enum": list(STREAM_MODES),
                    "default": "none",
                    "description": "Streaming requirement: 'none', 'yellowstone_grpc', or 'shred_stream'.",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "diagnose_solana_rpc_response",
        "description": "Diagnose one or two redacted Solana getTransaction or getBlock JSON-RPC responses or error codes (-32015 Transaction V1 version error, null, -32001 pruned history, HTTP 429 throttle, meta.err execution failure) locally.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "first_response": {
                    "type": "string",
                    "description": "Redacted JSON-RPC response string or error code (e.g. '-32015', 'HTTP 429', '{\"result\":null}'). Omit private keys and API URLs.",
                },
                "second_response": {
                    "type": "string",
                    "description": "Optional retry or second endpoint JSON-RPC response for the same transaction/slot.",
                },
            },
            "required": ["first_response"],
            "additionalProperties": False,
        },
    },
    {
        "name": "check_yellowstone_replay_window",
        "description": "Check whether a Solana gRPC disconnect slot distance fits inside a provider's replay buffer (default 10,000 slots) or requires getBlock archival backfill.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "checkpoint_slot": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Last fully persisted slot before disconnect.",
                },
                "head_slot": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Current head slot upon reconnecting.",
                },
                "replay_window_slots": {
                    "type": "integer",
                    "minimum": 1,
                    "default": 10000,
                    "description": "Provider replay buffer in slots.",
                },
            },
            "required": ["checkpoint_slot", "head_slot"],
            "additionalProperties": False,
        },
    },
    {
        "name": "estimate_price_polling_budget",
        "description": "Calculate monthly Solana token price REST calls, partial-batch cliffs (e.g. 100 vs 101 tokens), and shortest safe polling interval within a request cap.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tokens": {"type": "integer", "minimum": 1, "description": "Number of tokens tracked."},
                "refresh_seconds": {"type": "integer", "minimum": 1, "description": "Seconds between refreshes."},
                "days": {"type": "integer", "minimum": 1, "default": 30, "description": "Billing cycle days."},
                "batch_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 100, "description": "Max tokens per batched call (1-100)."},
                "monthly_cap": {"type": "integer", "minimum": 1, "default": 200000, "description": "Plan monthly request cap."},
            },
            "required": ["tokens", "refresh_seconds"],
            "additionalProperties": False,
        },
    },
    {
        "name": "probe_public_solana_slot",
        "description": "Read-only live check comparing one finalized Solana mainnet slot across Solana public mainnet and PublicNode (auto-retries -32015 with maxSupportedTransactionVersion=1; returns counts and status only).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slot": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Finalized public mainnet slot number to probe.",
                }
            },
            "required": ["slot"],
            "additionalProperties": False,
        },
    },
    {
        "name": "inspect_solana_token_forensics",
        "description": "Run a 3-layer read-only on-chain forensic check on a Solana SPL or Token-2022 mint: mint/freeze authorities & risky extensions, non-LP top holder concentration & fresh-wallet ratio, shared upstream SOL funder clusters, and coordinated same-slot bundles (returns anonymized IDs only).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mint": {
                    "type": "string",
                    "description": "Solana SPL or Token-2022 mint Base58 address (32-44 chars).",
                },
                "max_holders": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "default": 8,
                    "description": "Number of top non-program EOA holders to trace (1-20).",
                },
                "rpc_url": {
                    "type": "string",
                    "default": token_forensics.DEFAULT_PUBLIC_RPC,
                    "description": "Optional HTTPS Solana JSON-RPC endpoint supporting getTokenLargestAccounts. Defaults to MoltNode. No automatic provider switching.",
                },
            },
            "required": ["mint"],
            "additionalProperties": False,
        },
    },
]


def call_tool(name, arguments):
    args = arguments or {}
    if not isinstance(args, dict):
        raise ValueError("arguments must be an object")
    if name == "estimate_solana_rpc_costs":
        return compare_providers(
            standard_calls=args.get("standard_calls", 15_000_000),
            history_calls=args.get("history_calls", 5_000_000),
            heavy_method=args.get("heavy_method", "getBlock"),
            heavy_calls=args.get("heavy_calls", 1_000_000),
            peak_rps=args.get("peak_rps", 45.0),
            method_peak_rps=args.get("method_peak_rps"),
            stream_mode=args.get("stream_mode", "none"),
        )
    if name == "diagnose_solana_rpc_response":
        if "first_response" not in args:
            raise ValueError("first_response is required")
        return diagnose_rpc(args["first_response"], args.get("second_response"))
    if name == "check_yellowstone_replay_window":
        return replay(
            int(args["checkpoint_slot"]),
            int(args["head_slot"]),
            int(args.get("replay_window_slots", 10_000)),
        )
    if name == "estimate_price_polling_budget":
        return budget(
            int(args["tokens"]),
            int(args["refresh_seconds"]),
            int(args.get("days", 30)),
            int(args.get("batch_size", 100)),
            int(args.get("monthly_cap", 200_000)),
        )
    if name == "probe_public_solana_slot":
        slot = int(args["slot"])
        if not 0 <= slot < 2**64:
            raise ValueError("slot must be an unsigned 64-bit integer")
        return slotcheck.compare(slot)
    if name == "inspect_solana_token_forensics":
        if "mint" not in args:
            raise ValueError("mint is required")
        return token_forensics.inspect_token(
            mint=str(args["mint"]).strip(),
            max_holders=int(args.get("max_holders", 8)),
            rpc_url=str(args.get("rpc_url", token_forensics.DEFAULT_PUBLIC_RPC)).strip(),
        )
    raise KeyError(f"Unknown tool: {name}")


def handle_message(msg):
    """Process one JSON-RPC 2.0 dictionary and return a response dict (or None for notifications)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return {
            "jsonrpc": "2.0",
            "id": msg.get("id") if isinstance(msg, dict) else None,
            "error": {"code": -32600, "message": "Invalid Request"},
        }
    method = msg.get("method")
    req_id = msg.get("id")
    is_notification = "id" not in msg

    if is_notification:
        return None

    params = msg.get("params") or {}
    if method == "initialize":
        client_ver = params.get("protocolVersion") if isinstance(params, dict) else None
        version = client_ver if isinstance(client_ver, str) and client_ver else DEFAULT_PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": version,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Missing tool name"},
            }
        tname = params["name"]
        targs = params.get("arguments") or {}
        try:
            payload = call_tool(tname, targs)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                    "isError": tname == "inspect_solana_token_forensics" and "error" in payload,
                },
            }
        except KeyError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": str(exc)},
            }
        except RuntimeError:
            # Keep the stream usable even if a tool raises outside its normal error path.
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": "Tool execution failed. Check the provider and retry."}],
                    "isError": True,
                },
            }
        except (ValueError, TypeError) as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Input error: {exc}"}],
                    "isError": True,
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(instream=None, outstream=None):
    """Run MCP stdio loop supporting both newline-delimited JSON and Content-Length framing."""
    inp = instream or sys.stdin.buffer
    out = outstream or sys.stdout.buffer

    while True:
        line = inp.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue
        use_headers = False
        if stripped.lower().startswith(b"content-length:"):
            use_headers = True
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = inp.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            raw_body = inp.read(length)
        else:
            raw_body = stripped

        try:
            parsed = json.loads(raw_body.decode("utf-8"))
        except ValueError:
            resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
        else:
            resp = handle_message(parsed)

        if resp is not None:
            encoded = json.dumps(resp, separators=(",", ":")).encode("utf-8")
            if use_headers:
                out.write(f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii") + encoded)
            else:
                out.write(encoded + b"\n")
            out.flush()


if __name__ == "__main__":
    serve_stdio()
