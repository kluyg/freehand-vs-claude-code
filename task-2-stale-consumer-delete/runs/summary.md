| run | resolved | held-out | subtests | regression | wall min | cost $ | model calls | tool calls | in tok | out tok | ctx edits | patch | tests added | blocked net | end |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| claude-20261209T144235Z-r1 | YES | 3/3 | 12/12 | ok | 13.5 | 2.95 | 21 | 32 | 1,574,083 | 41,110 | n/a | 1 src, +309/-17 | 2 | 0 | success |
| claude-20261209T145746Z-r2 | YES | 3/3 | 12/12 | ok | 19.9 | 4.06 | 32 | 39 | 536,891 | 2,450 | n/a | 1 src, +314/-12 | 2 | 0 | success |
| claude-20261209T161818Z-r3 | YES | 3/3 | 12/12 | ok | 26.5 | 4.74 | 37 | 45 | 360,721 | 1,604 | n/a | 1 src, +370/-15 | 2 | 0 | success |
| freehand-20261209T135002Z-r1 | YES | 3/3 | 12/12 | ok | 50.8 | 6.96 | 31 | 31 | 1,985,358 | 45,340 | 0 | 1 src, +319/-14 | 2 | 0 | done |
| freehand-20261209T151929Z-r2 | YES | 3/3 | 12/12 | ok | 18.5 | 2.75 | 26 | 26 | 1,368,485 | 40,743 | 0 | 1 src, +346/-25 | 2 | 0 | done |
| freehand-20261209T153948Z-r3 | YES | 3/3 | 12/12 | ok | 36.8 | 4.47 | 26 | 26 | 1,485,362 | 41,817 | 0 | 1 src, +324/-14 | 2 | 0 | done |

| harness | version | runs | resolved | median wall min | median cost $ | median model calls |
|---|---|---|---|---|---|---|
| freehand | freehand 0.1.4 | 3 | 3/3 | 36.8 | 4.47 | 26 |
| claude | 2.1.337 (Claude Code) | 3 | 3/3 | 19.9 | 4.06 | 32 |

Notes: cost is each harness's own estimate at list prices. Input tokens are counted differently by the two harnesses, so compare them with care. With a handful of runs per side, treat differences as leads, not results.
