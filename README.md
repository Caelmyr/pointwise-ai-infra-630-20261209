# Anchor Run

Anchor Run replays the rollout desk for a frozen shadow-inference snapshot. Workers export signed integer logit scores with their own origins. A rollout desk reads score comparisons and can spend one canonical recheck slot. The slot can share the export that currently makes a rollback possible.

```sh
python3 -B -m anchorrun examples/shadow.ndjson
python3 -B -m anchorrun examples/pinned.ndjson
python3 -B -m unittest discover -s tests -v
```

Use Python 3.11 and the standard library. The command reads UTF-8 newline-delimited JSON from a path or from `-` for stdin. Outputs are one receipt per input line and flush in order. [The wire contract](docs/SPEC.md) covers records, score units, route gates, the recheck, and rollback. [Replay tools](docs/REPLAY.md) shows resource load and delivery commands.
