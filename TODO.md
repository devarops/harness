# Backlog

See `DESIGN.md` for the agreed design of the `harness tdd` loop.

- [*] Drop the score prompt, the median, and the count files.
      Test: preflight does not require the score prompt or the count files in `.gitignore`; the refactor writes no count file; `make tests` passes.
