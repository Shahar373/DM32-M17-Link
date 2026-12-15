# Integrated endurance run (60.01 min, SIMULATED)

Machine: Linux-6.18.44-fc-v1607-x86_64-with-glibc2.39, 4 CPUs, Python 3.13.18. **Development machine: not Raspberry Pi numbers.**

| Process | RSS first (KB) | RSS last (KB) | RSS max (KB) | slope 2nd half (KB/h) | threads | fds | CPU avg % | data first → last (B) |
|---|---|---|---|---|---|---|---|---|
| gateway | 78772 | 79363 | 79380 | 366.6 | 24 → 23 | 10 → 10 | 12.1 | 424176 → 3279336 |
| map | 54935 | 58748 | 58756 | 1207.8 | 3 → 3 | 11 → 11 | 0.61 | 172900 → 8908852 |
| home | 60711 | 64737 | 64772 | 385.2 | 11 → 12 | 12 → 15 | 0.75 | 317548 → 17667036 |

| API probe | n | p50 ms | p95 ms | p99 ms | max ms |
|---|---|---|---|---|---|
| gateway | 720 | 4.05 | 7.08 | 23.79 | 29.5 |
| gateway_msgs | 720 | 3.87 | 6.48 | 23.29 | 26.15 |
| map | 720 | 2.47 | 3.25 | 4.04 | 5.11 |
| home | 720 | 3.33 | 22.14 | 24.0 | 26.94 |
| home_msgs | 720 | 4.93 | 23.65 | 25.24 | 27.82 |

Errors: 0. Processes that exited early: none.
