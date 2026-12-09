| run | resolved | held-out | regression | wall min | cost $ | model calls | tool calls | in tok | out tok | ctx edits | patch | tests added | blocked net | end |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| claude-20261209T112845Z-r1 | YES | 3/3 | ok | 9.5 | 2.51 | 42 | 43 | 3,252,469 | 19,770 | n/a | 2 src, +79/-3 | 1 | 0 | success |
| claude-20261209T113924Z-r2 | YES | 3/3 | ok | 9.3 | 2.27 | 34 | 36 | 2,668,580 | 19,092 | n/a | 2 src, +123/-3 | 1 | 0 | success |
| claude-20261209T121411Z-r3 | YES | 3/3 | ok | 10.3 | 2.65 | 40 | 44 | 3,227,518 | 21,638 | n/a | 1 src, +50/-3 | 1 | 0 | success |
| freehand-20261209T105436Z-r1 | YES | 3/3 | ok | 32.9 | 4.52 | 49 | 49 | 2,843,654 | 44,905 | 0 | 3 src, +202/-15 | 2 | 0 | done |
| freehand-20261209T114951Z-r2 | YES | 3/3 | ok | 8.9 | 1.21 | 24 | 24 | 695,231 | 13,871 | 0 | 2 src, +75/-3 | 1 | 0 | done |
| freehand-20261209T120001Z-r3 | YES | 3/3 | ok | 13.0 | 2.31 | 39 | 38 | 1,731,283 | 27,680 | 0 | 2 src, +89/-1 | 1 | 0 | done |

| harness | version | runs | resolved | median wall min | median cost $ | median model calls |
|---|---|---|---|---|---|---|
| freehand | freehand 0.1.4 | 3 | 3/3 | 13.0 | 2.31 | 39 |
| claude | 2.1.337 (Claude Code) | 3 | 3/3 | 9.5 | 2.51 | 40 |

Notes: cost is each harness's own estimate at list prices. Input tokens are counted differently by the two harnesses, so compare them with care. With a handful of runs per side, treat differences as leads, not results.
