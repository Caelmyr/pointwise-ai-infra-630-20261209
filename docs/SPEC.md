# Replay contract

A rollout compares signed integer scores from one frozen inference snapshot. A worker's exported score differs from the canonical score by a constant signed origin. Each worker has an inclusive origin range. An anchor pair records the two workers' scores on the same calibration request. All observations for a snapshot must agree. Results retain exact integer score bounds for the origins allowed by the evidence. Bounds in a receipt can extend beyond signed 64 bits.

A route gate is either `high` (canonical score at or above the limit) or `low` (strictly below it). `enable` means all evidence-compatible scores pass, `hold` means none pass, and `unknown` means the current evidence allows both. Each route is independent except for the shared score origins. Printable identifiers are ASCII letters, digits, `-`, `_`, `:`, or `.`, with a letter or digit first and at most 64 characters.

The desk can issue at most one canonical recheck per batch from the registered samples. A check establishes the canonical score for its own sample. A shared check consumes a retained rollback receipt because it uses the export needed to restore the previous release. A spare check preserves it. The issue receipt reports `guaranteed`, the minimum number of journeys currently unknown that the check enables in any evidence-compatible result, and `retained`, whether a rollback receipt remains after issuing. A sample is eligible when its check can resolve unknown routes. When another eligible sample guarantees at least as many newly enabled routes and preserves at least as much rollback capability, with an improvement in one, issuing the weaker sample violates the rollout contract. When no stronger sample exists the desk may choose. `no_probe` leaves the batch open for additional offers.

`open` creates the sole live batch on the worker and advances the generation. Every accepted request echoes `op`, `batch`, `generation`, and `ok:true`. The other fields follow this table. Integer inputs are signed 64-bit JSON integers, except the canonical `reference` score. It may be any integer from `-(2^64-1)` to `2^64-1`, inclusive. It must also fit the evidence for the chosen sample.

| `op` | Fields besides `op` and `batch` | Result |
|---|---|---|
| `open` | `workers` up to 256 `{id,min,max}`, `anchors` up to 1024 `{a,b,left,right}`, `probes` up to 256 `{worker,sample,local,shared}`, `rollback` a receipt ID or null | `opened` and worker count |
| `offer` | `routes` up to 512 `{id,worker,score,limit,side}` | `accepted` count. Up to 100,000 unique route IDs per batch. No offers after issue or rollback. |
| `report` | `routes` an ordered list of up to 512 route IDs | `reports` with route and worker IDs, integer `low`, `high`, and `state` |
| `issue` | none | `issued`, `replay`, or `no_probe`, with a probe object or null. `replay` returns the existing issue while the batch is live. |
| `complete` | `token`, `sample`, `reference` | `completed` or `replay`. A changed score for the same token is rejected. |
| `rollback` | `receipt` | `restored`, withdrawing the batch from use. Later observations or issue requests cannot change that batch. |
| `status` | none | Total routes, `counts` by gate state, remaining rollback ID and `reverted` flag. Gate counts are zero after rollback. |
| `close` | none | Same fields as `status`, then release the worker for the next batch. |

Tokens are SHA-256 digests of compact ASCII JSON for `[generation,batch,worker,sample,local,shared]`. Completion and rollback requests use the indicated receipt for that batch. Bad lines are rejected with `ok:false`, physical `line`, `error`, and `detail`. They leave the affected state unchanged. Each line can hold 256 KiB excluding LF or CRLF. Exit status is 2 if any line is rejected and 0 otherwise. An I/O error exits with 1.
