# 🧑 Gate E: "Release sign-off"

Phase: P13 (branch `phase-13-polish`, Saver **1.0.0**). After this gate the agent merges and tags
`v1.0.0`. Fill in the **Result** column (pass / fail / notes) and report back.

**Safety:** E2 and E3 use a **copy** of the project, so your real `data/` folder is never edited by
hand. E5 is the only step on your real setup, and it goes through Saver as usual. Close any running
Saver before each step.

| Step | Action | Expected | Result (pass/fail/notes) |
|---|---|---|---|
| E1 | Fresh clone into a new folder, install, run (commands below) | Installs from scratch; `./saver` opens (with no backups, it's a fresh data folder) | |
| E2 | Copy the **whole** project folder (incl. `data/`) somewhere else, `./installer.sh --recreate` there, `./saver` | All your backups are present in the copy, and a restore from the copy works (portability) | |
| E3 | In the **copy** from E2: delete `data/ledger.json` (a `ledger.json.bak` is present), start `./saver` | A notice says the ledger was restored from the backup copy; backups intact. Then also try: delete one backup's entry by importing… see below | |
| E4 | Read the README section "Writing a module" | Clear enough to write a second module | |
| E5 | Back in the **original** folder: back up → play My Summer Car and save → restore the backup | Works; the game loads the restored state | |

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
Expected: an info banner/notice "ledger.json missing; restored from backup copy", and your backups are
listed. The `.bak` is one save behind, so the very last change you made in E2 may be missing. Saver
then lists that archive as untracked:

- An "N untracked archive(s) found" banner with an **Import** button means an archive exists that the
  restored ledger doesn't list. Click **Import**: it comes back.

Clean up afterwards with `rm -rf ~/saver-e2`.
