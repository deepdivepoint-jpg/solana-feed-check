"""One finalized Solana slot, two public endpoints, no wallet or local config."""

import argparse
import json
import urllib.error
import urllib.request

HOSTS = {
    "Solana": "https://api.mainnet-beta.solana.com",
    "PublicNode": "https://solana-rpc.publicnode.com",
}


def read(host, method, params):
    req = urllib.request.Request(
        HOSTS[host],
        data=json.dumps(
            dict(jsonrpc="2.0", id=1, method=method, params=params)
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            doc = json.loads(response.read(8_000_000))
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}", None
    except (OSError, ValueError, RecursionError):
        return "network or response error", None
    if not isinstance(doc, dict):
        return "invalid response", None
    if "error" in doc:
        error = doc["error"]
        code = error.get("code") if isinstance(error, dict) else None
        return str(code) if type(code) is int else "RPC error", None
    if "result" not in doc:
        return "invalid response", None
    value = doc["result"]
    return ("null" if value is None else "ok"), value


def compare(slot, request=read):
    checks = {}
    blocks = []
    for host in HOSTS:
        options = dict(
            commitment="finalized",
            transactionDetails="signatures",
            rewards=False,
            maxSupportedTransactionVersion=0,
        )
        status, result = request(host, "getBlock", [slot, options.copy()])
        checks[host] = record = {"initial": status}
        if status == "-32015":
            options["maxSupportedTransactionVersion"] = 1
            status, result = request(host, "getBlock", [slot, options])
        if status == "ok":
            if (
                isinstance(result, dict)
                and isinstance(result.get("blockhash"), str)
                and result["blockhash"]
                and isinstance(result.get("signatures"), list)
                and all(isinstance(s, str) and s for s in result["signatures"])
            ):
                record["count"] = len(result["signatures"])
                blocks.append((result["blockhash"], sorted(result["signatures"])))
            else:
                status = "invalid block"
        record["status"] = status
    if len(blocks) == 2:
        outcome = (
            "match" if blocks[0] == blocks[1] else "different blocks or signatures"
        )
    else:
        outcome = "inconclusive"
    return dict(slot=slot, commitment="finalized", endpoints=checks, comparison=outcome)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("slot", type=int, help="public mainnet slot number")
    args = p.parse_args()
    if not 0 <= args.slot < 2**64:
        p.error("use an unsigned 64-bit slot")
    result = compare(args.slot)
    print(json.dumps(result, indent=2))
    return {"match": 0, "inconclusive": 2}.get(result["comparison"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
