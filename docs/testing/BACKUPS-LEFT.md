# Backups left (header line)

| Step | Action | Expected | Result |
|---|---|---|---|
| BL1 | Open Saver, select My Summer Car | The table has no **Backups left** column. Under the "N files · size · game last saved" line: **Backups left: N** · then each new backup marks the oldest unstarred one for deletion | |
| BL2 | Hover that line | Tooltip explains: newest 10 unstarred kept, older ones deleted 60 days after marking, starred don't count | |
| BL3 | Back up now | N goes down by 1 (if it was above 0) | |
| BL4 | Star an unstarred backup, then unstar it | N goes up by 1, then back down | |
| BL5 | (if N is 0) look at the line | The **0** is orange and the text reads "each new backup marks the oldest unstarred one for deletion" | |
