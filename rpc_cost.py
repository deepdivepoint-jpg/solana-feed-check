"""Compare monthly Solana JSON-RPC and gRPC streaming bills across providers offline.

Uses published December 2026 credit multipliers, RPS ceilings, and overage formulas.
Contains no referral codes, telemetry, or network requests.
"""

import argparse
import json
import math

DEFAULT_EUR_USD = 1.08
# Solana Tracker / Helius / QuickNode
WEIGHTS = {"getBlock": (2, 1, 30), "getProgramAccounts": (10, 10, 30), "getAsset": (1, 10, 60)}
STREAM_MODES = ("none", "yellowstone_grpc", "shred_stream")


def ceil_millions(units):
    return (units + 999_999) // 1_000_000 if units > 0 else 0


def _pick_best(candidates):
    valid = [c for c in candidates if c is not None]
    if not valid:
        return None
    return min(valid, key=lambda c: (c["usd_equiv"], c["base_price"]))


def estimate_swiftnodes(std, hist, heavy, peak_rps, stream_mode):
    total_calls = std + hist + heavy
    if stream_mode != "none":
        return dict(
            provider="SwiftNodes",
            currency="USD",
            supported=False,
            reason="Shared RPS tiers do not bundle mainnet Yellowstone gRPC or raw shreds (use as REST leg in a split stack).",
            billed_units=total_calls,
            unit_label="requests (flat RPS, un-metered volume on paid plans)",
        )
    options = []
    if total_calls <= 250_000 and peak_rps <= 20:
        options.append(
            dict(tier="Free", base_price=0.0, overage_price=0.0, stream_addon=0.0, rps_limit=20)
        )
    if peak_rps <= 70:
        options.append(
            dict(tier="Starter (Flat RPS)", base_price=49.0, overage_price=0.0, stream_addon=0.0, rps_limit=70)
        )
    if peak_rps <= 150:
        options.append(
            dict(tier="Growth (Flat RPS)", base_price=89.0, overage_price=0.0, stream_addon=0.0, rps_limit=150)
        )
    for o in options:
        o["monthly_total"] = round(o["base_price"], 2)
        o["usd_equiv"] = o["monthly_total"]
    best = _pick_best(options)
    if not best:
        return dict(
            provider="SwiftNodes",
            currency="USD",
            supported=False,
            reason="Peak RPS exceeds published 150 RPS shared ceiling (custom/dedicated quote required).",
            billed_units=total_calls,
            unit_label="requests",
        )
    return dict(
        provider="SwiftNodes",
        currency="USD",
        supported=True,
        billed_units=total_calls,
        unit_label="requests (0 overage cap)",
        notes="Flat monthly pricing by RPS ceiling; unlimited monthly request volume.",
        **best,
    )


def estimate_solana_tracker(std, hist, heavy, peak_rps, stream_mode, eur_usd=DEFAULT_EUR_USD, method="getBlock"):
    credits = std * 1 + hist * 1 + heavy * WEIGHTS[method][0]
    if stream_mode == "shred_stream":
        return dict(
            provider="Solana Tracker",
            currency="EUR",
            supported=False,
            reason="Offers Yellowstone gRPC (€200/mo), not raw UDP shred streams.",
            billed_units=credits,
            unit_label=f"credits ({method} x{WEIGHTS[method][0]})",
        )
    tiers = [
        ("Free", 0.0, 500_000, 5, None),
        ("Developer", 39.0, 20_000_000, 50, 2.34),
        ("Growth", 129.0, 75_000_000, 150, 2.06),
        ("Business", 399.0, 200_000_000, 300, 2.39),
        ("Professional", 799.0, 500_000_000, 750, 1.92),
    ]
    options = []
    for name, base, inc, rps_cap, topup in tiers:
        if peak_rps > rps_cap:
            continue
        if credits <= inc:
            over = 0.0
        elif topup is not None:
            over = ceil_millions(credits - int(inc)) * topup
        else:
            continue
        bundled = name in ("Business", "Professional")
        stream_eur = 200.0 if stream_mode == "yellowstone_grpc" and not bundled else 0.0
        total_eur = round(base + over + stream_eur, 2)
        label = name + (" + Yellowstone gRPC" if stream_eur else "")
        options.append(
            dict(
                tier=label,
                base_price=base,
                overage_price=round(over, 2),
                stream_addon=stream_eur,
                rps_limit=None if math.isinf(rps_cap) else rps_cap,
                monthly_total=total_eur,
                usd_equiv=round(total_eur * eur_usd, 2),
            )
        )
    best = _pick_best(options)
    if not best:
        return dict(provider="Solana Tracker", currency="EUR", supported=False,
                    reason="Confirm dedicated pricing above 750 RPS.", billed_units=credits, unit_label="credits")
    return dict(
        provider="Solana Tracker",
        currency="EUR",
        supported=True,
        billed_units=credits,
        unit_label=f"credits ({method} x{WEIGHTS[method][0]})",
        notes="History getTransaction reads cost 1 credit; getBlock costs 2 credits. Standalone Yellowstone gRPC has a 10,000-slot replay buffer.",
        **best,
    )


def estimate_getblock(std, hist, heavy, peak_rps, stream_mode):
    cus = (std + hist) * 50 + heavy * 100
    stream_usd = 200.0 if stream_mode in ("yellowstone_grpc", "shred_stream") else 0.0
    shared = [
        ("Free", 0.0, 1_500_000, 20),
        ("Shared Starter", 49.0, 50_000_000, 100),
        ("Shared Advanced", 199.0, 220_000_000, 300),
        ("Shared Pro", 499.0, 600_000_000, 500),
    ]
    options = []
    for name, base, inc_cu, rps_cap in shared:
        if peak_rps <= rps_cap and cus <= inc_cu:
            if name == "Free" and stream_usd > 0:
                continue
            total = round(base + stream_usd, 2)
            options.append(
                dict(
                    tier=name + (" + Shred/gRPC Stream" if stream_usd else ""),
                    base_price=base,
                    overage_price=0.0,
                    stream_addon=stream_usd,
                    rps_limit=rps_cap,
                    monthly_total=total,
                    usd_equiv=total,
                )
            )
    if peak_rps <= 50:
        total = round(150.0 + stream_usd, 2)
        options.append(
            dict(
                tier="Limitless Solana (No CU Cap)" + (" + Shred/gRPC Stream" if stream_usd else ""),
                base_price=150.0,
                overage_price=0.0,
                stream_addon=stream_usd,
                rps_limit=50,
                monthly_total=total,
                usd_equiv=total,
            )
        )
    ded_stream = 200.0 if stream_mode == "shred_stream" else 0.0
    options.append(
        dict(
            tier="Dedicated Full Node (gRPC incl.)" + (" + Raw Shreds" if ded_stream else ""),
            base_price=2900.0,
            overage_price=0.0,
            stream_addon=ded_stream,
            rps_limit=None,
            monthly_total=round(2900.0 + ded_stream, 2),
            usd_equiv=round(2900.0 + ded_stream, 2),
        )
    )
    best = _pick_best(options)
    return dict(
        provider="GetBlock",
        currency="USD",
        supported=True,
        billed_units=cus,
        unit_label="Compute Units (~50 CU std / ~100 CU heavy)",
        notes="Limitless ($150/mo) removes CU caps up to 50 RPS. Managed Solana Shred/gRPC stream is $200/mo flat.",
        **best,
    )


def estimate_helius(std, hist, heavy, peak_rps, stream_mode, method="getBlock"):
    # Official Helius weights: standard RPC & getTransaction/getBlock = 1 credit; DAS, getProgramAccounts, getTransactionsForAddress = 10 credits. Overage = $5 / 1M credits.
    credits = std * 1 + hist * 1 + heavy * WEIGHTS[method][1]
    tiers = [
        ("Free", 0.0, 1_000_000, 10, False, False, None),
        ("Developer", 49.0, 10_000_000, 50, True, False, None),
        ("Business (LaserStream gRPC incl.)", 499.0, 100_000_000, 200, True, True, 1000.0),
        ("Professional (LaserStream gRPC incl.)", 999.0, 200_000_000, 500, True, True, 800.0),
    ]
    options = []
    for name, base, inc, rps_cap, allow_over, has_grpc, shred_cost in tiers:
        if peak_rps > rps_cap:
            continue
        if stream_mode == "yellowstone_grpc" and not has_grpc:
            continue
        if stream_mode == "shred_stream" and shred_cost is None:
            continue
        if credits > inc and not allow_over:
            continue
        over = ceil_millions(max(0, credits - inc)) * 5.0
        addon = shred_cost if stream_mode == "shred_stream" else 0.0
        total = round(base + over + addon, 2)
        options.append(
            dict(
                tier=name + (" + Raw Shreds" if addon else ""),
                base_price=base,
                overage_price=round(over, 2),
                stream_addon=addon,
                rps_limit=rps_cap,
                monthly_total=total,
                usd_equiv=total,
            )
        )
    best = _pick_best(options)
    if not best:
        return dict(
            provider="Helius",
            currency="USD",
            supported=False,
            reason="Peak RPS exceeds 500 RPS shared ceiling (dedicated node from $2,900/mo or +$100 per 100 RPS block on Pro).",
            billed_units=credits,
            unit_label=f"credits ({method} x{WEIGHTS[method][1]})",
        )
    return dict(
        provider="Helius",
        currency="USD",
        supported=True,
        billed_units=credits,
        unit_label=f"credits ({method} x{WEIGHTS[method][1]})",
        notes="Standard RPC and getTransaction cost 1 credit; DAS, getProgramAccounts, and getTransactionsForAddress cost 10 credits. Mainnet gRPC starts at Business ($499).",
        **best,
    )


def estimate_quicknode(std, hist, heavy, peak_rps, stream_mode, method="getBlock"):
    credits = (std + hist) * 30 + heavy * WEIGHTS[method][2]
    if stream_mode == "shred_stream":
        return dict(
            provider="QuickNode",
            currency="USD",
            supported=False,
            reason="Offers Yellowstone gRPC ($499 add-on or Scale+ included), not raw UDP shred streams.",
            billed_units=credits,
            unit_label=f"API credits ({method} x{WEIGHTS[method][2]})",
        )
    tiers = [
        ("Build", 49.0, 80_000_000, 50, 0.62, 499.0),
        ("Accelerate", 249.0, 450_000_000, 125, 0.58, 499.0),
        ("Scale (gRPC incl.)", 499.0, 950_000_000, 250, 0.54, 0.0),
        ("Business (gRPC incl.)", 999.0, 2_000_000_000, 500, 0.50, 0.0),
    ]
    options = []
    for name, base, inc, rps_cap, over_rate, grpc_fee in tiers:
        if peak_rps > rps_cap:
            continue
        over = ceil_millions(max(0, credits - inc)) * over_rate
        addon = grpc_fee if stream_mode == "yellowstone_grpc" else 0.0
        total = round(base + over + addon, 2)
        options.append(
            dict(
                tier=name + (" + gRPC Add-on" if addon else ""),
                base_price=base,
                overage_price=round(over, 2),
                stream_addon=addon,
                rps_limit=rps_cap,
                monthly_total=total,
                usd_equiv=total,
            )
        )
    best = _pick_best(options)
    if not best:
        return dict(
            provider="QuickNode",
            currency="USD",
            supported=False,
            reason="Peak RPS exceeds 500 RPS Business tier (Enterprise quote required).",
            billed_units=credits,
            unit_label=f"API credits ({method} x{WEIGHTS[method][2]})",
        )
    return dict(
        provider="QuickNode",
        currency="USD",
        supported=True,
        billed_units=credits,
        unit_label=f"API credits ({method} x{WEIGHTS[method][2]})",
        notes="30 API credits per standard Solana call (~2.66M calls on $49 Build). No permanent free tier after 1-month trial.",
        **best,
    )


def compare_providers(
    standard_calls=15_000_000,
    history_calls=5_000_000,
    heavy_calls=1_000_000,
    peak_rps=45.0,
    stream_mode="none",
    eur_usd=DEFAULT_EUR_USD,
    heavy_method="getBlock",
):
    if not isinstance(heavy_method, str) or heavy_method not in WEIGHTS:
        raise ValueError("Unsupported heavy_method")
    for name, val in (
        ("standard_calls", standard_calls),
        ("history_calls", history_calls),
        ("heavy_calls", heavy_calls),
    ):
        if not isinstance(val, int) or isinstance(val, bool) or not 0 <= val <= 10**12:
            raise ValueError(f"{name} must be an integer between 0 and 10^12")
    if isinstance(peak_rps, bool) or not isinstance(peak_rps, (int, float)) or not 0 <= peak_rps <= 100_000:
        raise ValueError("peak_rps must be between 0 and 100000")
    if stream_mode not in STREAM_MODES:
        raise ValueError(f"stream_mode must be one of {STREAM_MODES}")
    total_calls = standard_calls + history_calls + heavy_calls
    if total_calls > 0 and peak_rps * 30 * 86400 < total_calls:
        raise ValueError("peak_rps is too low to sustain the requested 30-day call volume")

    rows = [
        estimate_swiftnodes(standard_calls, history_calls, heavy_calls, peak_rps, stream_mode),
        estimate_solana_tracker(standard_calls, history_calls, heavy_calls, peak_rps, stream_mode, eur_usd, heavy_method),
        estimate_getblock(standard_calls, history_calls, heavy_calls, peak_rps, stream_mode),
        estimate_helius(standard_calls, history_calls, heavy_calls, peak_rps, stream_mode, heavy_method),
        estimate_quicknode(standard_calls, history_calls, heavy_calls, peak_rps, stream_mode, heavy_method),
    ]
    supported = sorted([r for r in rows if r["supported"]], key=lambda r: r["usd_equiv"])
    unsupported = [r for r in rows if not r["supported"]]

    split_stack = None
    if stream_mode != "none":
        rest_only = compare_providers(
            standard_calls=standard_calls,
            history_calls=history_calls,
            heavy_calls=heavy_calls,
            heavy_method=heavy_method,
            peak_rps=peak_rps,
            stream_mode="none",
            eur_usd=eur_usd,
        )["providers"]
        best_rest = next((r for r in rest_only if r["supported"]), None)
        stream_legs = [
            dict(provider="GetBlock Shred/gRPC Stream", currency="USD", monthly_total=200.0, usd_equiv=200.0)
        ]
        if stream_mode == "yellowstone_grpc":
            stream_legs.append(
                dict(
                    provider="Solana Tracker Yellowstone gRPC",
                    currency="EUR",
                    monthly_total=200.0,
                    usd_equiv=round(200.0 * eur_usd, 2),
                )
            )
        best_stream = min(stream_legs, key=lambda s: s["usd_equiv"])
        if best_rest:
            combo_usd = round(best_rest["usd_equiv"] + best_stream["usd_equiv"], 2)
            best_single_usd = supported[0]["usd_equiv"] if supported else None
            savings = round(best_single_usd - combo_usd, 2) if best_single_usd is not None else None
            split_stack = dict(
                rest_leg=dict(
                    provider=best_rest["provider"],
                    tier=best_rest["tier"],
                    currency=best_rest["currency"],
                    monthly_total=best_rest["monthly_total"],
                    usd_equiv=best_rest["usd_equiv"],
                ),
                stream_leg=best_stream,
                combined_usd_equiv=combo_usd,
                savings_vs_best_single_usd=savings if savings and savings > 0 else 0.0,
            )

    return dict(
        workload=dict(
            standard_calls=standard_calls,
            history_calls=history_calls,
            heavy_calls=heavy_calls,
            heavy_method=heavy_method,
            total_calls=total_calls,
            peak_rps=peak_rps,
            stream_mode=stream_mode,
            eur_usd_assumed=eur_usd,
        ),
        providers=supported + unsupported,
        split_stack=split_stack,
        pricing_checked="2026-12-22",
        assumptions="Selected method weights updated Dec 24. GetBlock CU estimates are approximate. Verify method caps and history coverage separately.",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--standard", type=int, default=15_000_000, help="monthly standard RPC calls")
    p.add_argument("--history", type=int, default=5_000_000, help="monthly getTransaction / history calls")
    p.add_argument("--heavy-method", choices=WEIGHTS, default="getBlock")
    p.add_argument("--heavy", type=int, default=1_000_000, help="monthly getProgramAccounts / DAS / getBlock calls")
    p.add_argument("--rps", type=float, default=45.0, help="peak requests per second")
    p.add_argument("--stream", choices=STREAM_MODES, default="none", help="streaming requirement")
    args = p.parse_args()
    try:
        out = compare_providers(
            standard_calls=args.standard,
            history_calls=args.history,
            heavy_calls=args.heavy,
            heavy_method=args.heavy_method,
            peak_rps=args.rps,
            stream_mode=args.stream,
        )
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
