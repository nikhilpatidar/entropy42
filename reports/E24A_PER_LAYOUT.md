# E24-A — per-layout resource export

Source: `results/live/e24a-v1.trials.jsonl` (192 trials). Machine-readable: `results/e24a-per-layout.json`.

| model | layout | n | correct | e2e | input tok | output tok | in/correct | out/correct | tot/correct | mean in | mean out | mean latency ms | median latency ms | trunc | err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | A:row_explicit | 16 | 16 | 1.000 | 55,944 | 4,005 | 3,496 | 250 | 3,747 | 3,496 | 250 | 5,302 | 3,472 | 0 | 0 |
| deepseek-v4.1-flash-1017 | B:col_lists | 16 | 14 | 0.875 | 44,594 | 14,569 | 3,185 | 1,041 | 4,226 | 2,787 | 911 | 9,299 | 7,134 | 1 | 0 |
| deepseek-v4.1-flash-1017 | C:col_anchor8 | 16 | 13 | 0.812 | 45,442 | 20,214 | 3,496 | 1,555 | 5,050 | 2,840 | 1,263 | 14,534 | 11,984 | 2 | 1 |
| deepseek-v4.1-flash-1017 | D:row_blocks4 | 16 | 16 | 1.000 | 57,872 | 4,643 | 3,617 | 290 | 3,907 | 3,617 | 290 | 5,631 | 4,519 | 0 | 0 |
| deepseek-v4.1-flash-1017 | E:defaults_rows | 16 | 16 | 1.000 | 54,348 | 3,877 | 3,397 | 242 | 3,639 | 3,397 | 242 | 16,181 | 5,042 | 0 | 0 |
| deepseek-v4.1-flash-1017 | F:structural | 16 | 16 | 1.000 | 55,235 | 4,413 | 3,452 | 276 | 3,728 | 3,452 | 276 | 5,225 | 4,180 | 0 | 0 |
| qwen3.8-flash | A:row_explicit | 16 | 16 | 1.000 | 54,996 | 4,454 | 3,437 | 278 | 3,716 | 3,437 | 278 | 5,279 | 4,284 | 0 | 0 |
| qwen3.8-flash | B:col_lists | 16 | 14 | 0.875 | 46,250 | 15,379 | 3,304 | 1,098 | 4,402 | 2,891 | 961 | 10,457 | 7,408 | 1 | 0 |
| qwen3.8-flash | C:col_anchor8 | 16 | 13 | 0.812 | 48,562 | 22,928 | 3,736 | 1,764 | 5,499 | 3,035 | 1,433 | 15,779 | 11,682 | 1 | 0 |
| qwen3.8-flash | D:row_blocks4 | 16 | 16 | 1.000 | 58,660 | 4,767 | 3,666 | 298 | 3,964 | 3,666 | 298 | 5,711 | 4,382 | 0 | 0 |
| qwen3.8-flash | E:defaults_rows | 16 | 16 | 1.000 | 54,255 | 4,125 | 3,391 | 258 | 3,649 | 3,391 | 258 | 4,976 | 4,249 | 0 | 0 |
| qwen3.8-flash | F:structural | 16 | 16 | 1.000 | 56,023 | 4,814 | 3,501 | 301 | 3,802 | 3,501 | 301 | 6,216 | 4,561 | 0 | 0 |
