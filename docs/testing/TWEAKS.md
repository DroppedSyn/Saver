# 🧑 Test script: Save tweaks (Saver 1.1.0)

Branch `feat-save-tweaks`. Fill in the **Result** column and report back; the agent merges after this.

**Safety:** every tweak makes a *Before tweak* backup first, and restoring it undoes the tweak. Make a
normal starred backup in T1 anyway, so you have your own known-good copy.

| Step | Action | Expected | Result (pass/fail/notes) |
|---|---|---|---|
| T1 | In My Summer Car, **save and quit through the menu** (fully closed). Open `./saver`, select My Summer Car, **Back up now** with label "before windshield", ★ | Backup created | |
| T2 | Look at the header | A **Save tweaks…** button next to *Open folder* | |
| T3 | Start the game (stay in the menu), then click **Save tweaks…** | Checkbox greyed out, warning "Close My Summer Car first", **Apply** disabled. Close the game again | |
| T4 | Game closed: **Save tweaks…** (or Ctrl+T) | "Windshield broken" is ticked (your save has a broken windshield); Apply disabled until you change something | |
| T5 | Untick it → **Apply** | "Save changed" message; a new **Before tweak** backup appears and is selected | |
| T6 | Start the game, load, go look at the car | Windshield is intact (not cracked, no glass on the ground) | |
| T7 | Quit with save. In Saver, select the **Before tweak** backup → Restore | Windshield is broken again in game (undo works). Then re-apply the tweak if you want it fixed | |

CLI equivalent (game closed): `./saver tweaks my_summer_car` and
`./saver tweaks my_summer_car --set windshield_broken=off --yes`.

If T6 shows a half-fixed state (e.g. cracks gone but glass shards still there), note exactly what you
see: the module only flips `WindshieldBroken` and may need to touch a related value too.
