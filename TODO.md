# Backlog

See `DESIGN.md` for the agreed design of the `harness tdd` loop.

- [*] Collect every failed criterion's pytest node.
      Test: a qed report with two failed criteria yields both nodes, deduplicated; a failed criterion without a pytest node aborts; `make tests` passes.

- [ ] Pass the exclusion set to make mutants.
      Test: the mutants helper passes `EXCLUDE="node1 node2"` as one argument; an empty set passes no `EXCLUDE`; `make tests` passes.

- [ ] Exclude every failed criterion at the gate.
      Test: with the active criterion red and another criterion red, the gate passes both nodes and counts the survivors; `make tests` passes.

- [ ] Refuse a green active criterion with another failure.
      Test: with the active criterion green and another criterion red, the gate names the failing criterion and does not run `make mutants`; `make tests` passes.

- [ ] Recompute the exclusion set after the survivor reset.
      Test: after a reset, the recheck runs `make mutants` with the criteria that are red in the restored state; `make tests` passes.

- [ ] Report a red baseline apart from a tool failure.
      Test: a nonzero run whose output contains `Failed to run clean test` reports a red baseline; any other nonzero run reports a tool failure; `make tests` passes.
