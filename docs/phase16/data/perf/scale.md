# Location scale run (20 reports per station, SYNTHETIC)

Machine: Linux-6.18.44-fc-v1607-x86_64-with-glibc2.39, 4 CPUs. **Not Raspberry Pi numbers.**

| Stations | Reports | Decode /s | Map ingest /s | Map stations | Repeats sent | Map repeats flagged / stored | Home ingest /s | Home repeats stored | Directory query ms | Map DB KB | Home DB KB | Peak RSS MB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 20 | 110266 | 18084 | 1 | 20 | 20 / 0 | 31587 | 0 | 0.08 | 60 | 140 | 21.4 |
| 10 | 200 | 209020 | 18161 | 10 | 200 | 200 / 0 | 55052 | 0 | 0.16 | 116 | 284 | 22.5 |
| 50 | 1000 | 255991 | 23524 | 50 | 500 | 500 / 0 | 55272 | 0 | 0.34 | 312 | 944 | 25.5 |
| 100 | 2000 | 266504 | 20816 | 100 | 500 | 500 / 0 | 50625 | 0 | 0.62 | 564 | 1740 | 28.8 |
| 500 | 10000 | 243786 | 15276 | 500 | 500 | 500 / 0 | 34436 | 0 | 2.66 | 2584 | 8260 | 46.7 |
| 1000 | 20000 | 245990 | 13997 | 1000 | 500 | 500 / 0 | 30643 | 0 | 7.7 | 5080 | 16368 | 69.4 |
