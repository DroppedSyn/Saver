# 🧑 Gate D: "Full GUI workflow on my real save"

Phase: P12 (branch `phase-12-gui-actions`, Saver 0.4.0). Real data. Start the app with `./saver`.
Fill in the **Result** column (pass / fail / notes) and report back.

Where things are: **Backup ▸ Restore… (Ctrl+R)**, **Backup ▸ Delete… (Del)**, **File ▸ Settings… (Ctrl+,)**.
Restore and Delete are also on the right-click menu of a backup row, and double-clicking a row opens Restore.

| Step | Action | Expected | Result (pass/fail/notes) |
|---|---|---|---|
| D1 | Start MSC, open Restore… on any backup | Restore is disabled with "Close My Summer Car before restoring". Quitting the game enables it within ~2 s |  pass |
| D2 | Inspect the restore dialog | `options.txt` and `trophies.txt` are unticked; the others are ticked; differs/same badges are shown; the checkbox **"Backup current save, which will be overwritten?"** is checked |  pass |
| D3 | Restore an older backup | Success message names the pre-restore backup; the game loads the older state |  pass |
| D4 | Untick the checkbox on another restore | Inline caution shown; no pre-restore row is created |  pass |
| D5 | Delete a starred backup | Delete stays disabled until "I understand…" is ticked |  pass (Delete via right-click / Backup menu / Del; user: "love it") |
| D6 | Settings → Retention: set keep = 2 → OK | The banner says N backups will be deleted on <date>; the Marked for deletion filter shows them; starred ones are never listed |  pass |
| D7 | Banner → Show, then Delete now (confirm) | The marked backups are gone. Set keep back to 10 |  pass |
| D8 | Copy `modules/my_summer_car.py` to `/tmp/mods/msc_copy.py`, change `id`/`display_name`, add `/tmp/mods` in Settings → Modules → Reload | The new game appears in the list without a restart. Remove it and reload → it disappears |  pass (test module /tmp/mods/msc_copy.py created by the agent after the shell command misfired) |
| D9 | Settings → Steam: set a bogus override for MSC | The game shows "not found" with a hint. Clear it → found again |  pass |
| D11 | Look at the header and table before/after D3, and after playing + saving in game (then F5) | The backup identical to your current save shows **● Current** (bold row) and the header says "● Current save matches the backup from …". After an in-game save + F5: "○ Current save isn't backed up yet". After a restore, the restored backup becomes Current |  pass |
| D12 | Overall look in Breeze Dark after the polish pass: main window, games list, restore/delete/backup/settings dialogs | Clear hierarchy (big game title, muted secondary text), blue Back up now button and filter pills, readable checkboxes in dialogs, text the same size as other KDE apps (Noto Sans 10) |  pass |
| D10 | General impression | Free-form feedback |  pass ("great work") |

Notes:
- **D6/D7 delete real backups.** With keep = 2, every unstarred backup except the newest two gets marked,
  and "Delete now" removes them. ★ star anything you want to keep before D6. (Starred backups are never
  marked.)
- D8 example (fish):
  ```fish
  mkdir -p /tmp/mods
  sed -e 's/id = "my_summer_car"/id = "msc_copy"/' -e 's/display_name = "My Summer Car"/display_name = "MSC Copy"/' modules/my_summer_car.py > /tmp/mods/msc_copy.py
  ```
  The copy points at the same save folder, so it shows the same files. That's expected.
- D9: type any non-existent path (e.g. `/tmp/nope`) into the override box and press OK; to undo, select it
  again, press **Clear** and OK.

**Gate D passed** (user, 2026-11-01: "all gates in D pass, great work").
