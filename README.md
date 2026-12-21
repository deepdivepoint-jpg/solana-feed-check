# Solana Feed Check

Compare two market data captures before buying a stream. Check if a Yellowstone gRPC checkpoint still fits your replay window and size a Solana token price poller. Python 3.9+, standard library only. The feed tools and browser checker run offline. Only the optional slot probe calls public RPCs.

## Diagnose a missing Solana transaction

[Open Solana RPC Check](https://deepdive-point.constellacycle.chatgpt.site/solana-rpc-check/?src=github) or download **rpc-check.html** and open it offline. No install or key. Paste redacted getTransaction or getBlock replies from the same cluster and commitment. Never include credentials or identifying values. Copy summary contains only classifications and suggested checks.

| Symptom | Try first |
|---|---|
| -32015 | Check the decoder and maxSupportedTransactionVersion before retrying. |
| getTransaction returns null | Verify cluster, finality and history coverage with a second endpoint. |
| -32001 | Check whether the requested slot is served on an archive endpoint. |
| HTTP 429 | Respect Retry-After, reduce bursts and check method-specific capacity. |
| meta.err populated | Inspect execution logs. A different endpoint cannot fix failed execution. |

On 21 Dec 2026 we sampled one transaction per slot across 16 older and 16 recent finalized Solana slots. Of 32 selected transactions, 12 produced version errors on at least one endpoint at ceiling 0. All 12 returned at ceiling 1 on the affected endpoints. One endpoint still returned null on all older samples. The sample is too small and selective to rank providers.

## Check a public slot

After cloning, run the optional Python probe on a known finalized mainnet slot.

```sh
python3 slotcheck.py 481300000
python3 -m unittest
```

The probe sends the slot with getBlock to the Solana public mainnet endpoint and PublicNode. Both see your network address. It compares block hashes and sorted signatures in memory and prints only counts and statuses. It retries -32015 once with ceiling 1. Exit codes are 0 for agreement, 1 for a disagreement, 2 for insufficient evidence or an invalid command. A missing block or throttle is inconclusive. No transaction is submitted. Avoid polling public endpoints in a loop.

## Try the sample

```sh
git clone https://github.com/deepdivepoint-jpg/solana-feed-check.git
cd solana-feed-check
python3 feedcheck.py compare reference.csv candidate.csv
python3 feedcheck.py budget 101 60 --batch 100 --cap 200000
python3 feedcheck.py replay 500000 510040 --window 10000
python3 -m unittest
```

| Synthetic example | Result | Decision |
|---|---|---|
| Five distinct events in each file | Four overlap, one extra candidate row repeats an ID | Check the two unmatched IDs in the source captures |
| First arrival, candidate minus reference | Median +10 ms, p95 +60 ms | Collect a longer sample before choosing a vendor |
| 101 prices, once per minute, 30 days | 86,400 calls, up from 43,200 for 100 prices | Budget for the partial second batch |
| 10,040 slots since checkpoint | 40 slots beyond the example window | Plan a historical backfill and check the earliest slot available |

## Bring two CSV files

Each capture must start with this exact header. Use one row per observation.

```csv
event_id,received_ms
t1,1000
t2,1050
```

Use stable event IDs across sources. For Solana, include the instruction and event indices with the transaction ID. For exchange trades, namespace trade IDs by venue and market. Exclude credentials, account details and raw payloads. Never upload captures in a public issue.

Align the time range, markets, filters, commitment and capture clock. Keep both files small enough to fit in memory. The tool stores the earliest receive time per ID and counts extra observations. Coverage uses unique reference IDs as the denominator. A reference can also be incomplete. Negative deltas mean the candidate arrived earlier. Percentiles use nearest ranks among matches. With no matches the deltas are null.

## Read the estimates

The budget assumes one call per batch, starts at time zero and excludes the end of the period. It returns the shortest whole-second interval within your request cap, or null when even one refresh cannot fit. Allow extra capacity for retries, other requests and peak rate limits. Replay compares **slot distance** only. Check server retention and boundary semantics before reconnecting.

[Interactive API planner](https://deepdive-point.constellacycle.chatgpt.site/?src=github) · [Replay checklist](https://deepdive-point.constellacycle.chatgpt.site/yellowstone-grpc-replay/) · [Historical trade data checklist](https://deepdive-point.constellacycle.chatgpt.site/compare-crypto-data/)

DeepDive Point maintains this tool. Our guides include marked affiliate links. We may earn a commission on paid subscriptions. The Python tools contain no referral codes or telemetry. The optional slot probe makes read-only network calls. The HTML calculator includes a labeled affiliate link to compare RPC plans.
