# 🧑 Gate C: "Does the GUI look and feel right?"

Phase: P11 (branch `phase-11-gui-shell`, Saver 0.3.0). Uses your real data (the Gate B backups).
Start the app with `./saver` from the project folder. Fill in the **Result** column (pass / fail /
notes) and report back.

This phase covers viewing, backing up, starring and editing. **Restore, Delete, the toolbar Star button
and Settings are greyed out on purpose** ("coming in the next phase"); they arrive in P12 / Gate D.

| Step | Action | Expected | Result (pass/fail/notes) |
|---|---|---|---|
| C1 | `./saver` | The window opens sharp on the 3440×1440 display, uses the native KDE look, and shows the Gate B backups | |
| C2 | Click My Summer Car | The header shows the path, size, last-saved time and Steam Cloud warning | |
| C3 | Back up now → label "gate C", tick "Keep forever" | A new ★ row appears at the top; the status bar confirms | |
| C4 | Back up now again immediately | Duplicate prompt; "No" aborts | |
| C5 | Click ☆ on an older row, then click ★ again | It toggles both ways. The Retention column changes "Kept forever" ↔ blank | |
| C6 | Edit a label/notes in the details pane, restart the app | The edits persist | |
| C7 | Resize panes, close, reopen | The layout is remembered | |
| C8 | Start a second `./saver` while the first is open | "Saver is already running" | |
| C9 | General impression: readability, spacing, column widths | Free-form feedback → becomes fix commits | |

Notes:
- C6: a label saves when you press Enter or click elsewhere; notes save when you click out of the
  notes box.
- Shortcuts: Ctrl+B back up, F5 refresh. The filter buttons (All / ★ Starred / Marked) and the search
  box sit above the table.
- While Saver's window is open, `./saver <command>` on the command line is refused with exit 3 (by
  design: one Saver at a time).
