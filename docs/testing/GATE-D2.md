# 🧑 Gate D2: "Nothing changed (visibly)"

Phase: P12b (branch `phase-12b-uikit`, Saver 0.5.0). The GUI's internals were reorganised into a reusable
`uikit` package plus small Saver components. **Nothing should look or behave differently from the end of
Gate D.** Start with `./saver`. Fill in the **Result** column (pass / fail / notes) and report back.

| Step | Action | Expected | Result (pass/fail/notes) |
|---|---|---|---|
| D2-1 | `./saver`, look around the main window and every dialog (Back up now, Restore…, Delete…, Settings…) | Looks and behaves exactly as at the end of Gate D (same layout, colours, text, remembered window size) | | pass |
| D2-2 | Back up, star/unstar (★ column and Ctrl+D), edit a label, restore (with the checkbox), delete | All work as before; ● Current, Backups left and banners update as before | | pass |
| D2-3 | Menus, toolbar, right-click menu, shortcuts (Ctrl+B / Ctrl+R / Ctrl+D / F2 / Del / F5 / Ctrl+1/2/3 / Ctrl+,) | All present and working | | pass |
| D2-4 | Skim `src/uikit/README.md` | Clear enough to reuse the kit in another project | | pass |

Notes:
- The agent compared offscreen screenshots of the main window and all four dialogs before and after the
  refactor, in both the Breeze Dark palette and light: the dialogs are pixel-identical, and the main
  window differs only in run-specific text (file times, random backup id).

**Gate D2 passed** (user, 2026-11-01). Follow-up: the D8 test module was still loaded (`/tmp/mods` left in Settings → extra module folders); the agent deleted `/tmp/mods/msc_copy.py`, and the user removes the folder entry in Settings.
