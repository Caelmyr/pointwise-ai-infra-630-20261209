# Anchor Run project design

领域 AI Infra 与底层算法  
子方向 训练与批推理数值对齐

## Modules

| ID | Responsibility | Main contract and dependencies | Source | Tests |
|---|---|---|---|---|
| M1 Fit | Reconcile frozen score coordinates | Worker bounds and calibrated score receipts | `anchorrun/fit/reconcile.py` `anchorrun/fit/model.py` | `tests/test_fit.py` |
| M2 Release | Issue a recheck and maintain rollback | Consumes fit and per-route eligibility | `anchorrun/release/planner.py` `anchorrun/release/batch.py` | `tests/test_release.py` |
| M3 Wire | Decode requests and flush ordered receipts | Binds score data and release results to a snapshot | `anchorrun/wire/decode.py` `anchorrun/wire/session.py` | `tests/test_wire.py` `tests/test_cli.py` `tests/test_roundtrip.py` |

## Contract checks

| ID | Condition | Source | Test |
|---|---|---|---|
| TRAP-31 | Anchors can arrive out of order and in either direction | `anchorrun/fit/reconcile.py` | `tests/test_fit.py::TestFit::test_pinned_chain_is_independent_of_input_order` |
| TRAP-32 | Conflicting observations may look individually admissible | `anchorrun/fit/reconcile.py` | `tests/test_fit.py::TestFit::test_conflicting_cycle_rejects_snapshot` |
| TRAP-33 | Only a high gate accepts exact equality | `anchorrun/fit/model.py` | `tests/test_fit.py::TestFit::test_gate_boundary_uses_exact_integer` |
| TRAP-35 | A repeat cannot spend the replay slot again | `anchorrun/release/batch.py` | `tests/test_release.py::TestRelease::test_repeat_issue_and_completion` |
| TRAP-06 | A bad offer does not partially alter the route table | `anchorrun/wire/session.py` | `tests/test_wire.py::TestWire::test_failed_offer_is_atomic` |
