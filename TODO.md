# Backlog

See `DESIGN.md` for the agreed design of the `harness tdd` loop.

- [x] Score the refactor with make score.
      Test: the refactor loop runs `make score` once for the before commit and once for the after commit with the touched files; `make tests` passes.

- [ ] Abort when make score cannot score.
      Test: a nonzero `make score` exit and an output without a `<score>` marker each abort the run; `make tests` passes.

- [ ] Check make score in preflight.
      Test: preflight runs `make --dry-run score` and aborts when it fails; `make tests` passes.

- [ ] Drop the score prompt, the median, and the count files.
      Test: preflight does not require the score prompt or the count files in `.gitignore`; the refactor writes no count file; `make tests` passes.
