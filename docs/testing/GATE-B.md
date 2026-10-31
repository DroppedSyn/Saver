# 🧑 Gate B: "Does the core really protect my save?"

Phase: P10 (branch `phase-10-cli`, Saver 0.2.0). **Real data, real `data/` folder.** This is the first
time Saver writes to your data. Run every command from the project folder
(`cd /mnt/peripheralSSD/ai_core/project_saver`). Fill in the **Result** column (pass / fail / notes) and
report back.

**Optional extra safety net before you start:** copy your save folder somewhere by hand, e.g.
`cp -a "/mnt/peripheralSSD/SteamLibrary/steamapps/compatdata/516750/pfx/drive_c/users/steamuser/AppData/LocalLow/Amistech/My Summer Car" ~/msc-save-manual-copy`

Tip: `./saver list` shows the IDs. Wherever a step says `<B2 id>`, use the ID that B2 printed. Any
unique prefix of 4+ characters works, e.g. `./saver star 3f2a`. New backups get UUID4 ids. A backup
made before that change keeps its old timestamp-style id, and both kinds work.

| Step | Action | Expected | Result (pass/fail/notes) |
|---|---|---|---|
| B1 | `./saver locations` | Shows My Summer Car, the real path, 6 files, ~1.7 MiB (≈1.8 MB), the Steam Cloud warning || pass |
| B2 | `./saver backup my_summer_car --label "gate B baseline"` | Prints the new id, size and money/days. No errors || pass |
| B3 | `./saver backup my_summer_car` again (without playing) | Refused as a duplicate, naming B2's id (exit 1; check with `echo $status` in fish) || pass (refused, naming the baseline id; seen as "identical to existing backup 20261031T222224Z-14605e") |
| B4 | Play MSC briefly, **save in game**, quit the game. `./saver backup my_summer_car --label "after play"` | New backup; money/days reflect the new state || pass |
| B5 | `./saver list` | Two rows, newest first, money/days columns filled || pass |
| B6 | Start MSC, leave it at the menu. `./saver restore <B2 id> --yes` | **Refused**: "Close My Summer Car before restoring" (exit 2) || pass |
| B7 | Quit MSC. `./saver restore <B2 id> --yes` | Restores; reports a pre-restore backup id. `./saver list` shows a pre-restore row || pass |
| B8 | Launch MSC and load | The game is in the **baseline** state (B2), not the B4 state || pass |
| B9 | Quit. `./saver restore <pre-restore id> --yes` | Back to the B4 state (verify in game) || pass |
| B10 | `./saver star <B2 id>`; `./saver list --starred` | B2 shows ★ || pass |
| B11 | `./saver delete <B2 id> --yes` | Refused (starred). With `--force-starred` → deleted || pass |
| B12 | Inspect `data/` in a file manager | `ledger.json` is readable; archives are in `backups/my_summer_car/default/` || pass |
| B13 | Note any Steam Cloud prompt that appeared at B8/B9 launch | Record it in the Result column (informs §18) || pass: no Steam Cloud prompt appeared at B8/B9 launch |

Notes:
- By default a restore brings back `defaultES2File.txt`, `items.txt`, `meshsave.txt` and `graveyard.txt`.
  `options.txt` and `trophies.txt` are left alone unless you add `--all-files` or `--files …`.
- B9 also makes another pre-restore backup (of the baseline state). That's expected.
- If anything goes wrong, nothing is lost: every restore first backs up the current save, and
  `./saver list` shows those as `pre-restore` rows.

**Gate B passed** (user report on 2026-10-31: "all passed, no steam prompt").
