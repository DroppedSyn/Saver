# 🧑 Gate A: "Does it install and launch on my machine?"

Phase: P00 (branch `phase-00-scaffold`). Fill in the **Result** column (pass / fail / notes) and report back.

| Step | Action | Expected | Result (pass/fail/notes) |
|---|---|---|---|
| A1 | In fish: `cd /mnt/peripheralSSD/ai_core/project_saver; ./installer.sh` | Finishes with "Installed. Run: …/saver" | pass (user approved the gate: "excellent. next is a go") |
| A2 | `./saver --version` | `saver 0.1.0` | pass (user approved the gate: "excellent. next is a go") |
| A3 | `./saver` | An empty "Saver" window opens and looks sharp (not blurry) on the main monitor | pass (user approved the gate: "excellent. next is a go") |
| A4 | `cd ~; /mnt/peripheralSSD/ai_core/project_saver/saver --version` | Works from another dir | pass (user approved the gate: "excellent. next is a go") |
| A5 | `./installer.sh --recreate` | Rebuilds the venv; `data/` is untouched | pass (user approved the gate: "excellent. next is a go") |
| A6 | (optional) `./installer.sh --desktop` | "Saver" appears in the KDE app launcher and opens the window | pass (user approved the gate: "excellent. next is a go") |

Notes:
- A5: to check that `data/` is untouched, run `touch data/marker` first, and confirm `data/marker` still
  exists afterwards. Then delete it with `rm data/marker`.
- A6: undo it later with `./installer.sh --uninstall-desktop`.
