# 🧑 Gate E: "Release sign-off"

Phase: P13 (branch `phase-13-polish`, Saver **1.0.0**). After this gate the agent merges and tags
`v1.0.0`. Fill in the **Result** column (pass / fail / notes) and report back.

**Safety:** E2 and E3 use a **copy** of the project, so your real `data/` folder is never edited by
hand. E5 is the only step on your real setup, and it goes through Saver as usual. Close any running
Saver before each step.

| Step | Action | Expected | Result (pass/fail/notes) |
|---|---|---|---|
| E1 | Fresh clone into a new folder, install, run (commands below) | Installs from scratch; `./saver` opens (with no backups, it's a fresh data folder) | | pass |
| E2 | Copy the **whole** project folder (incl. `data/`) somewhere else, `./installer.sh --recreate` there, `./saver` | All your backups are present in the copy, and a restore from the copy works (portability) | | pass |
| E3 | In the **copy** from E2: delete `data/ledger.json` (a `ledger.json.bak` is present), start `./saver` | A notice says the ledger was restored from the backup copy, and your backups are listed. Because the `.bak` is one change behind, you'll also see **one** of: "N backup archive(s) are missing" (a backup you deleted last; its row is greyed and can be deleted) **or** "N untracked archive(s) found" with an **Import** button (a backup you made last; Import brings it back) | | pass |
| E4 | Read the README section "Writing a module" | Clear enough to write a second module | | pass |
| E5 | Back in the **original** folder: back up → play My Summer Car and save → restore the backup | Works; the game loads the restored state | | pass |

## Commands

E1 (fish), uses a scratch folder:
```fish
git clone /mnt/peripheralSSD/ai_core/project_saver ~/saver-e1 --branch phase-13-polish
cd ~/saver-e1
./installer.sh
./saver
```
Close it, then clean up with `rm -rf ~/saver-e1`.

E2:
```fish
cp -a /mnt/peripheralSSD/ai_core/project_saver ~/saver-e2
cd ~/saver-e2
./installer.sh --recreate
./saver
```
Note: the copy points at the **same** game save folder, so a restore from the copy really restores your
save (it backs up the current one first, as always). Restore something harmless, e.g. the newest backup.

E3 (in `~/saver-e2`, Saver closed):
```fish
rm data/ledger.json
./saver
```
Expected: a notice "ledger.json missing; restored from backup copy", and your backups are listed.
The `.bak` is one change behind, so the last change you made shows up as either:
- **"N backup archive(s) are missing"**, if your last change was a delete. That backup is back in the
  list, greyed out with an "archive missing" tooltip; delete it. (Agent rehearsal on a copy of your data:
  this is the case you'll see, from the Gate D2 delete.)
- **"N untracked archive(s) found"** with an **Import** button, if your last change was a new backup.
  Click **Import** and it comes back.

Clean up afterwards with `rm -rf ~/saver-e2`.

**Gate E passed** (user, 2026-11-01: "E passed!! :D"). Released as v1.0.0.
