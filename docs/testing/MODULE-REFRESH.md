# Removing modules refreshes the games list

| Step | Action | Expected | Result |
|---|---|---|---|
| MR1 | Settings → Modules: add a folder containing a module, press OK | Its game appears in the Games list | |
| MR2 | Settings → Modules: remove that folder, press OK | The game disappears from the list right away | |
| MR3 | Add the folder back (OK), then delete/move the module's `.py` file and press Refresh (F5) | The game disappears | |
| MR4 | Put the file back, press Refresh | The game reappears | |
