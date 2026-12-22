"""Read-only Solana token mint, holder-cohort, upstream-funder, and slot-bundle forensics.

Zero external dependencies (Python 3.9+ standard library only).
Anonymizes all wallet and signature identifiers in output (no raw Base58 addresses emitted).
"""

import argparse
import collections
import hashlib
import json
import time
import urllib.error
import urllib.request

DEFAULT_PUBLIC_RPC = "https://solana-rpc.publicnode.com"
SYSTEM_PROGRAM = "1" * 32
B58_ALPHABET = (
    "123456789ABCDEFGHJKLMNPQRSTUVW"
    "XYZabcdefghijkmnopqrstuvwxyz"
)
B58_INDEX = {ch: idx for idx, ch in enumerate(B58_ALPHABET)}
RISKY_EXTENSIONS = {
    "permanentDelegate",
    "transferFeeConfig",
    "transferHook",
    "nonTransferable",
    "pausable",
}


def decode_base58(s):
    if not isinstance(s, str) or not (32 <= len(s) <= 44):
        raise ValueError("Solana pubkey must be a 32-44 character Base58 string")
    val = 0
    for ch in s:
        if ch not in B58_INDEX:
            raise ValueError(f"Invalid Base58 character: {ch!r}")
        val = val * 58 + B58_INDEX[ch]
    leading_zeros = len(s) - len(s.lstrip("1"))
    raw = bytes(leading_zeros) + (
        val.to_bytes((val.bit_length() + 7) // 8, "big") if val else b""
    )
    if len(raw) != 32:
        raise ValueError(f"Decoded pubkey length must be 32 bytes (got {len(raw)})")
    return raw


def mask_id(pubkey):
    """Deterministic anonymized 10-hex digest label so raw Base58 never leaks to reports."""
    digest = hashlib.sha256(pubkey.encode("utf-8")).hexdigest()[:10]
    return f"id_{digest}"


class RpcThrottleError(RuntimeError):
    pass


def make_rpc_requester(rpc_url=DEFAULT_PUBLIC_RPC, timeout=12):
    if not isinstance(rpc_url, str) or not rpc_url.startswith("https://"):
        raise ValueError("rpc_url must start with https://")

    def call(method, params):
        req = urllib.request.Request(
            rpc_url,
            data=json.dumps(
                {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
            ).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "SolanaFeedCheck/0.4"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                doc = json.loads(resp.read(8_000_000))
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise RpcThrottleError("HTTP 429 rate limit reached on RPC endpoint") from exc
            raise RuntimeError(f"RPC HTTP {exc.code}") from exc
        except (OSError, ValueError) as exc:
            raise RuntimeError("RPC network or JSON decode failure") from exc

        if not isinstance(doc, dict):
            raise RuntimeError("Invalid JSON-RPC envelope")
        if "error" in doc:
            err = doc["error"]
            code = err.get("code") if isinstance(err, dict) else None
            if code in (429, -32005):
                raise RpcThrottleError("RPC endpoint throttled request")
            raise RuntimeError(f"RPC error code {code}")
        return doc.get("result")

    return call


def _extract_pubkey(entry):
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        return entry.get("pubkey")
    return None


def _extract_funder(tx_doc, holder):
    """Identify upstream SOL funder or fee-payer distinct from holder in earliest transaction."""
    if not isinstance(tx_doc, dict):
        return None
    meta = tx_doc.get("meta")
    tx = tx_doc.get("transaction")
    if not isinstance(meta, dict) or not isinstance(tx, dict):
        return None
    msg = tx.get("message")
    if not isinstance(msg, dict):
        return None
    keys_raw = msg.get("accountKeys") or []
    keys = [_extract_pubkey(k) for k in keys_raw]
    if not keys or holder not in keys:
        return None

    pre = meta.get("preBalances") or []
    post = meta.get("postBalances") or []
    fee = int(meta.get("fee") or 0)
    holder_idx = keys.index(holder)
    holder_gain = (
        (post[holder_idx] - pre[holder_idx])
        if holder_idx < len(pre) and holder_idx < len(post)
        else 0
    )

    best_sender = None
    best_drop = 0
    for idx, k in enumerate(keys):
        if not k or k == holder or k == SYSTEM_PROGRAM:
            continue
        if idx < len(pre) and idx < len(post):
            drop = pre[idx] - post[idx]
            net_sent = drop - (fee if idx == 0 else 0)
            if net_sent > best_drop and (holder_gain > 0 or idx == 0):
                best_drop = net_sent
                best_sender = k

    if best_sender:
        return best_sender
    payer = keys[0]
    if payer and payer != holder and payer != SYSTEM_PROGRAM:
        return payer
    return None


def inspect_token(
    mint,
    max_holders=8,
    rpc_url=DEFAULT_PUBLIC_RPC,
    request_fn=None,
    now_ts=None,
):
    """Run 3-layer read-only forensic inspection on a Solana token mint."""
    decode_base58(mint)
    if not isinstance(max_holders, int) or isinstance(max_holders, bool) or not (1 <= max_holders <= 20):
        raise ValueError("max_holders must be an integer between 1 and 20")

    call = request_fn or make_rpc_requester(rpc_url=rpc_url)
    now = int(now_ts if now_ts is not None else time.time())

    try:
        # Layer 1: Mint account & authorities
        acct_res = call(
            "getAccountInfo", [mint, {"encoding": "jsonParsed", "commitment": "finalized"}]
        )
        val = acct_res.get("value") if isinstance(acct_res, dict) else None
        if not isinstance(val, dict):
            raise ValueError("Mint account not found on-chain")

        program_owner = val.get("owner", "")
        data = val.get("data") if isinstance(val.get("data"), dict) else {}
        program_label = data.get("program") or (
            "spl-token-2022" if "Tokenz" in str(program_owner) else "spl-token"
        )
        parsed = data.get("parsed") if isinstance(data.get("parsed"), dict) else {}
        if parsed.get("type") not in ("mint", None):
            raise ValueError("Target address is not an SPL token mint")
        info = parsed.get("info") if isinstance(parsed.get("info"), dict) else {}

        decimals = int(info.get("decimals", 0))
        raw_supply = int(info.get("supply", "0"))
        mint_auth = bool(info.get("mintAuthority"))
        freeze_auth = bool(info.get("freezeAuthority"))

        risky_exts = []
        for ext in info.get("extensions") or []:
            if isinstance(ext, dict):
                ename = ext.get("extension")
                if ename in RISKY_EXTENSIONS:
                    if ename == "transferFeeConfig":
                        cfg = (ext.get("state") or {}).get("newerTransferFee") or {}
                        bps = int(cfg.get("transferFeeBasisPoints") or 0)
                        if bps > 0:
                            risky_exts.append(f"transferFeeConfig({bps}bps)")
                    else:
                        risky_exts.append(ename)

        if raw_supply <= 0:
            sup_res = call("getTokenSupply", [mint, {"commitment": "finalized"}])
            sval = sup_res.get("value") if isinstance(sup_res, dict) else {}
            raw_supply = int(sval.get("amount") or 0)

        # Layer 2: Top 20 token accounts & owner classification (EOA vs Program/LP Vault)
        largest_res = call("getTokenLargestAccounts", [mint, {"commitment": "finalized"}])
        top_accounts = (largest_res.get("value") if isinstance(largest_res, dict) else None) or []
        ta_addrs = [a["address"] for a in top_accounts if isinstance(a, dict) and a.get("address")][:20]

        owner_balances = collections.Counter()
        if ta_addrs:
            ta_infos = (
                call("getMultipleAccounts", [ta_addrs, {"encoding": "jsonParsed", "commitment": "finalized"}])
                or {}
            ).get("value") or []
            for raw_item, ta_doc in zip(top_accounts, ta_infos):
                amt = int(raw_item.get("amount") or 0)
                if amt <= 0:
                    continue
                t_parsed = (
                    ((ta_doc or {}).get("data") or {}).get("parsed")
                    if isinstance(ta_doc, dict) and isinstance(ta_doc.get("data"), dict)
                    else {}
                )
                owner_pk = ((t_parsed or {}).get("info") or {}).get("owner") or raw_item["address"]
                owner_balances[owner_pk] += amt

        unique_owners = [pk for pk, _ in owner_balances.most_common(20)]
        is_program_vault = {}
        if unique_owners:
            owner_docs = (
                call("getMultipleAccounts", [unique_owners, {"encoding": "base64", "commitment": "finalized"}])
                or {}
            ).get("value") or []
            for pk, odoc in zip(unique_owners, owner_docs):
                if odoc is None:
                    is_program_vault[pk] = False
                else:
                    acct_owner = odoc.get("owner", SYSTEM_PROGRAM)
                    raw_b64 = (odoc.get("data") or [""])[0] if isinstance(odoc.get("data"), list) else ""
                    is_program_vault[pk] = bool(
                        odoc.get("executable") or acct_owner != SYSTEM_PROGRAM or len(raw_b64) > 0
                    )

        eoa_holders = [(pk, bal) for pk, bal in owner_balances.most_common(20) if not is_program_vault.get(pk, False)]
        vault_holders = [(pk, bal) for pk, bal in owner_balances.most_common(20) if is_program_vault.get(pk, False)]

        pct = lambda amt: round((100.0 * amt / raw_supply), 2) if raw_supply > 0 else 0.0
        top5_eoa_pct = pct(sum(b for _, b in eoa_holders[:5]))
        top10_eoa_pct = pct(sum(b for _, b in eoa_holders[:10]))
        vault_pct = pct(sum(b for _, b in vault_holders))

        # Layer 3: Cohort freshness, upstream SOL funder clustering, and coordinated slot bundles
        inspected = eoa_holders[:max_holders]
        fresh_count = 0
        funder_groups = collections.defaultdict(list)
        entry_slots = []
        holder_rows = []

        for pk, bal in inspected:
            sigs = call("getSignaturesForAddress", [pk, {"limit": 25, "commitment": "finalized"}]) or []
            tx_count = len(sigs)
            oldest = sigs[-1] if sigs else None
            oldest_ts = oldest.get("blockTime") if isinstance(oldest, dict) else None
            oldest_slot = oldest.get("slot") if isinstance(oldest, dict) else None
            is_fresh = bool(
                tx_count < 15 or (isinstance(oldest_ts, int) and (now - oldest_ts) < 48 * 3600)
            )
            if is_fresh:
                fresh_count += 1

            funder_pk = None
            if isinstance(oldest, dict) and oldest.get("signature"):
                tx_doc = call(
                    "getTransaction",
                    [
                        oldest["signature"],
                        {
                            "encoding": "jsonParsed",
                            "maxSupportedTransactionVersion": 1,
                            "commitment": "finalized",
                        },
                    ],
                )
                funder_pk = _extract_funder(tx_doc, pk)
                if oldest_slot is None and isinstance(tx_doc, dict):
                    oldest_slot = tx_doc.get("slot")

            masked_holder = mask_id(pk)
            masked_funder = mask_id(funder_pk) if funder_pk else None
            if masked_funder:
                funder_groups[masked_funder].append(masked_holder)
            if isinstance(oldest_slot, int):
                entry_slots.append((oldest_slot, masked_holder))

            holder_rows.append(
                {
                    "holder_id": masked_holder,
                    "supply_pct": pct(bal),
                    "recent_tx_sampled": tx_count,
                    "fresh_wallet": is_fresh,
                    "funder_id": masked_funder,
                    "earliest_sampled_slot": oldest_slot,
                }
            )

        shared_clusters = [
            {"funder_id": fid, "funded_holders": hlist, "wallet_count": len(hlist)}
            for fid, hlist in funder_groups.items()
            if len(hlist) >= 2
        ]
        shared_clusters.sort(key=lambda c: -c["wallet_count"])

        # Detect coordinated slot bundles (holders whose earliest sampled slot is within <= 2 slots)
        entry_slots.sort(key=lambda x: x[0])
        slot_bundles = []
        idx = 0
        while idx < len(entry_slots):
            base_slot = entry_slots[idx][0]
            cluster_wallets = [entry_slots[idx][1]]
            end_idx = idx + 1
            while end_idx < len(entry_slots) and entry_slots[end_idx][0] - base_slot <= 2:
                cluster_wallets.append(entry_slots[end_idx][1])
                end_idx += 1
            if len(cluster_wallets) >= 2:
                slot_bundles.append(
                    {
                        "anchor_slot": base_slot,
                        "max_slot_delta": entry_slots[end_idx - 1][0] - base_slot,
                        "wallet_count": len(cluster_wallets),
                        "holders": cluster_wallets,
                    }
                )
                idx = end_idx
            else:
                idx += 1

        fresh_ratio_pct = round(100.0 * fresh_count / len(inspected), 1) if inspected else 0.0

        signals = []
        if mint_auth:
            signals.append("MINT_AUTHORITY_ACTIVE")
        if freeze_auth:
            signals.append("FREEZE_AUTHORITY_ACTIVE")
        if risky_exts:
            signals.append("RISKY_TOKEN2022_EXTENSION")
        if top10_eoa_pct >= 35.0:
            signals.append("HIGH_TOP10_CONCENTRATION")
        if len(inspected) >= 3 and fresh_ratio_pct >= 50.0:
            signals.append("HIGH_FRESH_WALLET_COHORT")
        if shared_clusters:
            signals.append("SHARED_UPSTREAM_FUNDER")
        if slot_bundles:
            signals.append("COORDINATED_SLOT_BUNDLE")

        high_triggers = {
            "FREEZE_AUTHORITY_ACTIVE",
            "SHARED_UPSTREAM_FUNDER",
            "RISKY_TOKEN2022_EXTENSION",
        }
        if any(s in high_triggers for s in signals) or len(signals) >= 3:
            risk_level = "high"
        elif signals:
            risk_level = "elevated"
        else:
            risk_level = "low"

        return {
            "mint_id": mask_id(mint),
            "throttled": False,
            "program": program_label,
            "decimals": decimals,
            "authorities": {
                "mint_authority_active": mint_auth,
                "freeze_authority_active": freeze_auth,
                "risky_extensions": risky_exts,
            },
            "distribution": {
                "top5_eoa_supply_pct": top5_eoa_pct,
                "top10_eoa_supply_pct": top10_eoa_pct,
                "program_or_lp_vault_pct": vault_pct,
                "eoa_holders_inspected": len(inspected),
                "fresh_wallet_count": fresh_count,
                "fresh_wallet_pct": fresh_ratio_pct,
            },
            "forensics": {
                "shared_funder_clusters": shared_clusters,
                "coordinated_slot_bundles": slot_bundles,
                "sampled_top_holders": holder_rows,
            },
            "signals": signals,
            "risk_level": risk_level,
            "disclaimer": "Deterministic on-chain metrics only (redacted identifiers). Not financial advice.",
        }
    except RpcThrottleError as exc:
        return {
            "mint_id": mask_id(mint),
            "throttled": True,
            "error": str(exc),
            "next_step": "Public RPC rate limit reached. Supply a dedicated HTTPS RPC endpoint (--rpc-url) or lower max_holders.",
        }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mint", help="Solana SPL / Token-2022 mint Base58 address")
    p.add_argument("--holders", type=int, default=8, help="top EOA holders to trace (1-20)")
    p.add_argument("--rpc-url", default=DEFAULT_PUBLIC_RPC, help="HTTPS Solana JSON-RPC endpoint")
    args = p.parse_args()
    try:
        report = inspect_token(args.mint, max_holders=args.holders, rpc_url=args.rpc_url)
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(report, indent=2))
    return 2 if report.get("throttled") else 0


if __name__ == "__main__":
    raise SystemExit(main())
