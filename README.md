# Solana Feed Check

**Try it in your browser** · [Diagnose HTTP 429](https://deepdivepoint-jpg.github.io/solana-rpc-check/?src=github#429) · [Investigate a null transaction](https://deepdivepoint-jpg.github.io/solana-rpc-check/?src=github#null) · [Compare two trade exports](https://deepdivepoint-jpg.github.io/compare-crypto-data/?src=github)

Start with an example, then switch to your own redacted input. The browser processes your data locally. The hosted tools count aggregate steps with a footer opt-out. No account or API key is required.

Compare two market data captures before buying a stream, diagnose Solana JSON-RPC errors offline, compare monthly RPC and Yellowstone gRPC bills across five providers, and check whether a stream disconnect still fits your replay window.

- **Zero dependencies**: Python 3.9+, standard library only (`pip install` not required).
- **Privacy & zero telemetry**: Offline calculators and response diagnostics run locally. Slot probes query two public endpoints. Token forensics sends the mint and related account and transaction lookups to the selected RPC. Never paste secrets into an assistant or use credentials in a shared URL.
- **MCP Server included**: Plug directly into **Claude Code**, **Cursor**, **Claude Desktop**, or **Windsurf** via `mcp_server.py`.

## Start with one question

| Problem | First action | Next check |
|---|---|---|
| Two exports have the same row count | Run `python3 feedcheck.py compare reference.csv candidate.csv` from the clone | Expect four matching IDs in the example. [Compare your own captures locally](https://deepdivepoint-jpg.github.io/compare-crypto-data/?src=github). |
| Transaction missing or HTTP 429 | Ask your MCP client to diagnose a redacted reply offline | [Check history and request limits](https://deepdivepoint-jpg.github.io/solana-rpc-check/?src=github). |
| Considering a higher RPC tier | Run `python3 rpc_cost.py --standard 10000000 --history 0 --heavy 0 --rps 45 --stream none` | [Edit this 10M-call example](https://deepdivepoint-jpg.github.io/?src=github#light) and check method limits. |

**Checking trading costs?** [Estimate Hyperliquid builder fees](https://deepdivepoint-jpg.github.io/hyperliquid-builder-fees/?src=github) using your monthly volume and historical rates across 11 apps.

## Use as an MCP Server (Claude Code, Cursor, Claude Desktop)

`mcp_server.py` implements the Model Context Protocol over `stdio` using only the Python standard library. It exposes six tools to your AI coding assistant:

| MCP Tool | What it checks | Network calls |
|---|---|---|
| `estimate_solana_rpc_costs` | Monthly bill, credit multipliers (QuickNode 30x/60x, Helius 10x DAS/GPA, Solana Tracker 1x/2x/10x, flat-rate SwiftNodes & GetBlock), overages, and split-stack savings | None (offline) |
| `diagnose_solana_rpc_response` | Redacted `getTransaction` / `getBlock` replies (`-32015` Transaction V1 ceiling, `null`, `-32001` pruned ledger, `HTTP 429`, `meta.err`) | None (offline) |
| `check_yellowstone_replay_window` | Slot distance vs provider replay buffer (e.g., 10,000 slots) after a gRPC disconnect | None (offline) |
| `estimate_price_polling_budget` | 30-day token price polling volume, partial-batch cliffs (100 vs 101 tokens), and minimum safe refresh interval | None (offline) |
| `probe_public_solana_slot` | Cross-checks one finalized mainnet slot across Solana public mainnet and PublicNode (auto-retries `-32015` at ceiling 1) | Read-only public RPC |
| `inspect_solana_token_forensics` | 3-layer SPL / Token-2022 mint forensics: mint/freeze authority & extensions, non-LP top holder share & fresh-wallet ratio, shared upstream SOL funder clusters, and same-slot bundles | Read-only public or custom RPC |

### Quick setup

Clone the repository once:

```sh
git clone https://github.com/deepdivepoint-jpg/solana-feed-check.git
cd solana-feed-check
```

**Claude Code CLI:**

```sh
claude mcp add solana-feed-check -- python3 "$(pwd)/mcp_server.py"
```

**Cursor (`.cursor/mcp.json`) or Claude Desktop (`claude_desktop_config.json`):**

```json
{
  "mcpServers": {
    "solana-feed-check": {
      "command": "python3",
      "args": ["/ABSOLUTE/PATH/TO/solana-feed-check/mcp_server.py"]
    }
  }
}
```

## Compare Solana RPC & gRPC bills from the CLI

Normalize credit multipliers, RPS ceilings, and standalone gRPC / Shred stream add-ons across SwiftNodes, Solana Tracker, GetBlock, Helius, and QuickNode:

```sh
python3 rpc_cost.py --standard 15000000 --history 5000000 --heavy 1000000 --rps 45 --method-rps 5 --stream yellowstone_grpc
```

- `--standard`: monthly standard calls (`getAccountInfo`, `getBalance`, `getSlot`, `sendTransaction`)
- `--history`: monthly historical transaction reads (`getTransaction`, `getSignaturesForAddress`)
- `--heavy`: monthly count for one method. Select with --heavy-method, default getBlock (also getProgramAccounts or getAsset)
- `--rps`: peak requests per second required
- `--method-rps`: peak of the selected method within the total (MCP `method_peak_rps`). For a single-method workload the total peak is used. Mixed traffic without this field returns unranked, conditional estimates.
- `--stream`: `none`, `yellowstone_grpc`, or `shred_stream`

Prices are planning estimates. [Solana Tracker](https://www.solanatracker.io/solana-rpc), [Helius](https://www.helius.dev/pricing) and [QuickNode](https://www.quicknode.com/api-credits/sol) assign different weights. Method limits can be lower than the RPS shown. GetBlock CU weights are approximate.

When `--stream` is set to `yellowstone_grpc` or `shred_stream`, the output also computes a `split_stack` combination (pairing the lowest-cost flat/credit REST provider with a standalone stream) when supported. Yellowstone uses account and transaction updates. GetBlock raw shreds over gRPC require decoding and do not substitute for Yellowstone. Dedicated quotes are excluded. The December raw shred offer is removed from estimates after the review deadline (25 Dec 2026, 07:00 UTC). Recheck [terms](https://getblock.io/shred-streams/) for availability. Raw feed savings are not calculated. SwiftNodes REST tiers include 300 and 600 RPS. The model uses monthly prices before prepayment discounts. Verify method caps and history coverage before purchasing.

## Diagnose a missing Solana transaction

[Open Solana RPC Check](https://deepdivepoint-jpg.github.io/solana-rpc-check/?src=github) or open **rpc-check.html** offline in any browser. The hosted website counts aggregate events automatically with a footer opt-out. The offline copy, CLI and MCP send no usage metrics. Paste redacted `getTransaction` or `getBlock` replies from the same cluster and commitment. Never include credentials or private keys.

| Symptom | Try first |
|---|---|
| `-32015` | Check your decoder for Transaction V1 support and retry with `maxSupportedTransactionVersion: 1`. |
| `getTransaction` returns `null` | Verify cluster, finality, and history retention against a second archive endpoint. |
| `-32001` | Block pruned locally; probe `getFirstAvailableBlock` or query an archive endpoint. |
| `HTTP 429` | Respect `Retry-After`, smooth bursts, and check method-specific RPS buckets. |
| `meta.err` populated | Inspect program execution logs. Changing RPC providers cannot reverse an on-chain error. |

On 21 Dec 2026 we sampled one transaction per slot across 16 older and 16 recent finalized Solana slots. Of 32 selected transactions, 12 produced `-32015` version errors on at least one endpoint at ceiling 0 and succeeded at ceiling 1. One endpoint returned `null` on all 16 older samples.

## Check a public slot

Run the optional read-only Python probe on a finalized mainnet slot:

```sh
python3 slotcheck.py 481300000
```

The probe queries Solana public mainnet and PublicNode, retries `-32015` once with ceiling 1, compares blockhashes and sorted signature sets in memory, and prints only counts and status (`0` match, `1` mismatch, `2` inconclusive). Avoid polling public endpoints in a loop.

## Run 3-layer Solana token mint forensics from the CLI

Inspect SPL and Token-2022 mints for active mint/freeze authorities, risky Token-2022 extensions (`permanentDelegate`, `transferFeeConfig`, `transferHook`, `nonTransferable`), non-LP top holder concentration, fresh-wallet cohort ratios, shared upstream SOL funders, and coordinated 0–2 slot bundles:

```sh
python3 token_forensics.py <MINT_BASE58_ADDRESS> --holders 8
```

By default, token forensics uses [MoltNode](https://moltnode.ag/solana), a shared mainnet RPC that routes requests to upstream providers. The selected provider receives the mint, account and transaction lookups. Set MCP `rpc_url` or CLI `--rpc-url` to choose another HTTPS endpoint. The tool never switches endpoints on its own.

The report samples up to 20 ranked token accounts, then traces up to 25 recent signatures per selected owner. The oldest sampled transaction may differ from the first transaction ever made. Empty signature lists and null transactions each get one retry. Holders with no visible signatures have unknown freshness and are excluded from the freshness ratio. Compare `holders_with_history` with `eoa_holders_inspected` before interpreting the sample. An incomplete account batch, persistent null transaction or RPC failure returns an error with the failed method, without a risk rating. MCP sets `isError` and stays connected. The CLI exits with code 2. For HTTP 403, check access to the method. For HTTP 429, wait before retrying.

All wallet and funder identifiers in the JSON report are deterministically anonymized (`id_<10hex>`) so raw addresses never leak into logs or issue trackers. Pass `--rpc-url https://...` to use a dedicated archive/high-RPS endpoint for 14–20 holder deep traces.

## Compare two normalized market feeds & size polling budgets

```sh
python3 feedcheck.py compare reference.csv candidate.csv
python3 feedcheck.py budget 101 60 --batch 100 --cap 200000
python3 feedcheck.py replay 500000 510040 --window 10000
python3 -m unittest
node test_rpc.cjs
```

The additional website integration tests (`test_hub.cjs` and `test_bundle.cjs`) require a sibling website checkout with its dist directory.

Each CSV capture must start with `event_id,received_ms` (one row per observation, no credentials or raw payloads).

[Multi-RPC & gRPC Cost Hub](https://deepdivepoint-jpg.github.io/?src=github) · [Token Bundle & Funding Scanner](https://deepdivepoint-jpg.github.io/solana-bundle-check/?src=github) · [Hyperliquid Perp Fee Audit](https://deepdivepoint-jpg.github.io/hyperliquid-builder-fees/?src=github) · [Dec 2026 RPC Pricing Benchmarks](https://deepdivepoint-jpg.github.io/solana-rpc-pricing/?src=github) · [Replay Checklist](https://deepdivepoint-jpg.github.io/yellowstone-grpc-replay/) · [Historical Trade Data Checklist](https://deepdivepoint-jpg.github.io/compare-crypto-data/)

DeepDive Point maintains this toolkit. The Python CLI tools and MCP server contain no referral codes, telemetry, or hidden fee injection. Our web comparison pages and `rpc-check.html` include clearly labeled affiliate links (`Ad`) where paid subscriptions may earn us a commission at no extra cost to you.

<!-- mcp-name: io.github.deepdivepoint-jpg/solana-feed-check -->
