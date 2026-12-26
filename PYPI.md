# Solana Feed Check

Check Solana RPC errors, estimate a monthly RPC bill and compare trade captures. Python 3.9+, no runtime dependencies.

**Try it in your browser** · [Diagnose HTTP 429](https://deepdivepoint-jpg.github.io/solana-rpc-check/?src=pypi#429) · [Investigate a null transaction](https://deepdivepoint-jpg.github.io/solana-rpc-check/?src=pypi#null) · [Compare two trade exports](https://deepdivepoint-jpg.github.io/compare-crypto-data/?src=pypi)

Start with an example, then switch to your own redacted input. The browser processes your data locally. The hosted tools count aggregate steps with a footer opt-out. No account or API key is required.

## Run an offline estimate

```sh
python -m pip install solana-feed-check
solana-rpc-cost --standard 10000000 --history 0 --heavy 0 --rps 45 --stream none
```

[Edit the same workload in your browser](https://deepdivepoint-jpg.github.io/?src=pypi#light) to compare method limits and monthly costs. For trade reconciliation, [check Hyperliquid builder fees](https://deepdivepoint-jpg.github.io/hyperliquid-builder-fees/?src=pypi) using your monthly volume.

## Compare local files

```sh
solana-feed-compare compare reference.csv candidate.csv
```

Use two files from the same venue, pair and time interval. See the [file format and example files](https://github.com/deepdivepoint-jpg/solana-feed-check#start-with-one-question).

## Connect an MCP client

Use `solana-feed-check` as the stdio command in your MCP client. It waits for JSON-RPC messages. For a terminal estimate use `solana-rpc-cost` instead.

| MCP Tool | What it checks | Network calls |
|---|---|---|
| `estimate_solana_rpc_costs` | Monthly bill, credit multipliers (QuickNode 30x/60x, Helius 10x DAS/GPA, Solana Tracker 1x/2x/10x, flat-rate SwiftNodes & GetBlock), overages, and split-stack savings | None (offline) |
| `diagnose_solana_rpc_response` | Redacted `getTransaction` / `getBlock` replies (`-32015` Transaction V1 ceiling, `null`, `-32001` pruned ledger, `HTTP 429`, `meta.err`) | None (offline) |
| `check_yellowstone_replay_window` | Slot distance vs provider replay buffer (e.g., 10,000 slots) after a gRPC disconnect | None (offline) |
| `estimate_price_polling_budget` | 30-day token price polling volume, partial-batch cliffs (100 vs 101 tokens), and minimum safe refresh interval | None (offline) |
| `probe_public_solana_slot` | Cross-checks one finalized mainnet slot across Solana public mainnet and PublicNode (auto-retries `-32015` at ceiling 1) | Read-only public RPC |
| `inspect_solana_token_forensics` | 3-layer SPL / Token-2022 mint forensics: mint/freeze authority & extensions, non-LP top holder share & fresh-wallet ratio, shared upstream SOL funder clusters, and same-slot bundles | Read-only public or custom RPC |

The CLI and MCP server send no usage analytics. The two network tools contact public or user-selected RPC services. Do not share credentials or private keys.

[Source and setup instructions](https://github.com/deepdivepoint-jpg/solana-feed-check) · MIT

<!-- mcp-name: io.github.deepdivepoint-jpg/solana-feed-check -->
