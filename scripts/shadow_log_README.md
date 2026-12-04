# Shadow log (fix D1)

Written only by the **Shadow columns** Action (`.github/workflows/shadow-columns.yml` on main). Never hand-edited.

For each provisional row in `data/whats_live.json`, the board's numbers rebuilt with that row switched (off for a live row, on for a waiting row), plus `all_off`, next to the live numbers, at each run, for games not yet kicked off.

- `<league>/<year>_w<WW>.csv.gz` (ISO week of the run): `built, col, kind, key, qty, value`. `col=live` is stored in full; every other column only where it differs from live (empty value = the column has no number there).
- `runs.csv`: one line per run and board (columns, failures, how well the shadow's live build matched the published board, size).
- `runs_columns.csv`: one line per run, board and column, with its result. A column that ran and changed nothing has no rows in the weekly file but is listed here.

Read it with `scripts/shadow_read.py` on main (`git worktree add ../shadow-log shadow-log`).
