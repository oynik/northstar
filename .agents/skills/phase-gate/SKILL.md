---
name: phase-gate
description: Run before closing any phase.
---
1. Run `make check` (or the Windows equivalent listed in `README.md`) and report the real output.
2. Compare the work with the phase gate in `docs/IMPLEMENTATION_PLAN.md`.
3. Scan the diff for secrets, raw data, and real channel names or raw IDs.
4. List what is missing. Do not merge or tag; ask the user.
