# Backlog

See `DESIGN.md` for the agreed design of the `harness tdd` loop.

- [*] Drop the score prompt, the median, and the count files.
      Test: preflight requires `make score` but not the score prompt or the count files; the refactor scores both sides through `make score` and logs the CRAP weakness count without a median; `make tests` passes.
