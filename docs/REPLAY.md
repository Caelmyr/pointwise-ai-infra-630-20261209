# Replay tools

```sh
python3 -B tools/make-load.py spare > spare.ndjson
python3 -B -m anchorrun spare.ndjson > receipts.ndjson
python3 -B tools/check-receipts.py spare.ndjson receipts.ndjson
```

The `shared` preset uses the same route input shape and a shared slot for the eastern sample. Both presets default to 60,000 route offers. `--packet` changes offer count per record. `--pairs`, `--bulk` and `--audit` select route group sizes. The tools cover request delivery and aggregate status. Full business verification includes the returned intervals and follow-up operations.

```sh
docker run --rm --pull=never --network none --read-only --cpus 1 -v "$PWD:/anchor:ro" -w /anchor python:3.11-slim python3 -B -m anchorrun examples/shadow.ndjson
```
