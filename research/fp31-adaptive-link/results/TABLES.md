<!-- SPDX-License-Identifier: MIT; written by bench/criteria.py -->
# Result tables

SIMULATION. 40 conversations of 10 minutes a scenario; every column met the same channels, turns and random numbers. Not measured intelligibility.

## Talk time with usable frames, mean of both directions, %

| Scenario | fixed HD | fixed Standard | fixed strong-code 3200 | fixed long range | fixed Codec2 1600 | A symmetric | B directional | C hybrid | B, three modes | own signal only | oracle (raw) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| strong static | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| weak static | 0.1 | 0.0 | 21.6 | 72.8 | 98.9 | 72.8 | 72.8 | 72.8 | 98.9 | 72.8 | 98.9 |
| very weak static | 0.0 | 0.0 | 0.0 | 0.6 | 82.0 | 0.6 | 0.6 | 0.6 | 82.0 | 0.6 | 82.0 |
| gradual separation | 55.7 | 50.4 | 61.4 | 68.1 | 76.3 | 66.5 | 65.4 | 66.3 | 71.2 | 67.8 | 76.4 |
| threshold oscillation | 46.9 | 32.6 | 58.8 | 76.9 | 98.7 | 76.9 | 76.3 | 76.9 | 86.4 | 73.0 | 98.7 |
| asymmetric 6 dB | 50.0 | 50.0 | 50.4 | 76.6 | 98.9 | 76.6 | 76.6 | 76.6 | 98.9 | 50.0 | 98.9 |
| asymmetric, shadowed | 75.6 | 70.6 | 80.0 | 84.8 | 90.5 | 83.3 | 82.1 | 82.4 | 86.5 | 77.4 | 90.5 |
| shadowing 6 dB | 72.8 | 68.7 | 76.7 | 80.6 | 85.7 | 78.9 | 77.6 | 78.5 | 81.1 | 76.9 | 85.7 |
| slow fading 1 Hz | 52.0 | 47.6 | 58.9 | 67.1 | 75.0 | 67.1 | 67.1 | 67.1 | 74.9 | 52.2 | 75.1 |
| fast fading 10 Hz | 18.0 | 8.2 | 41.9 | 75.4 | 84.4 | 75.4 | 75.4 | 75.4 | 84.4 | 18.9 | 85.0 |
| burst losses | 74.9 | 74.8 | 74.9 | 75.0 | 74.9 | 75.0 | 75.0 | 75.0 | 74.9 | 74.9 | 75.0 |
| interference 7 s in 35 s | 77.5 | 77.5 | 77.5 | 77.5 | 77.6 | 77.5 | 77.5 | 77.5 | 77.5 | 77.5 | 77.6 |
| random interference at one end | 85.5 | 85.4 | 86.0 | 92.2 | 99.6 | 90.2 | 90.2 | 90.2 | 95.0 | 85.7 | 99.6 |
| frequency offset 1200 Hz | 24.7 | 0.9 | 86.8 | 97.7 | 99.4 | 97.7 | 97.7 | 97.7 | 98.0 | 97.7 | 99.4 |
| clock mismatch 50 ppm | 75.8 | 15.5 | 92.7 | 99.6 | 99.7 | 99.6 | 99.6 | 99.6 | 99.6 | 99.6 | 99.7 |
| missing feedback 50 % | 74.6 | 70.6 | 78.0 | 81.8 | 86.9 | 80.7 | 79.6 | 80.5 | 83.6 | 78.4 | 87.0 |
| missing feedback 100 % | 74.2 | 70.2 | 77.5 | 81.4 | 86.5 | 81.4 | 81.4 | 81.4 | 86.5 | 77.8 | 86.5 |
| delayed feedback | 71.2 | 66.5 | 75.3 | 80.0 | 86.0 | 78.7 | 77.0 | 77.8 | 81.3 | 76.0 | 86.0 |
| corrupted feedback 20 % | 74.0 | 69.3 | 78.1 | 82.5 | 87.9 | 80.9 | 79.4 | 80.5 | 83.0 | 78.5 | 87.9 |
| simultaneous changes | 49.6 | 49.5 | 51.0 | 78.6 | 98.9 | 75.6 | 72.0 | 75.5 | 90.7 | 73.4 | 98.9 |
| reboot of either radio | 96.4 | 96.4 | 96.4 | 96.4 | 96.4 | 96.4 | 96.4 | 96.4 | 96.4 | 96.4 | 96.4 |
| long silence, then PTT | 59.6 | 59.6 | 63.0 | 86.1 | 99.5 | 86.1 | 86.1 | 86.1 | 99.5 | 86.1 | 99.5 |
| complete loss and recovery | 79.5 | 79.5 | 79.5 | 79.5 | 79.5 | 79.5 | 79.5 | 79.5 | 79.5 | 79.5 | 79.5 |
| one direction dead | 50.0 | 50.0 | 50.0 | 50.0 | 49.9 | 50.0 | 50.0 | 50.0 | 49.9 | 50.0 | 50.0 |
| one FP3 peer | 83.6 | 80.8 | 41.7 | 41.7 | 41.7 | 82.2 | 82.2 | 82.2 | 82.2 | 82.2 |  |

## The worse direction, %

| Scenario | fixed HD | fixed Standard | fixed strong-code 3200 | fixed long range | fixed Codec2 1600 | A symmetric | B directional | C hybrid | B, three modes | own signal only | oracle (raw) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| strong static | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| weak static | 0.0 | 0.0 | 20.0 | 71.4 | 98.6 | 71.4 | 71.4 | 71.4 | 98.6 | 71.4 | 98.6 |
| very weak static | 0.0 | 0.0 | 0.0 | 0.4 | 80.7 | 0.4 | 0.4 | 0.4 | 80.7 | 0.4 | 80.7 |
| gradual separation | 53.4 | 48.0 | 59.1 | 65.6 | 74.5 | 63.9 | 62.9 | 63.6 | 69.2 | 65.2 | 74.5 |
| threshold oscillation | 44.4 | 30.6 | 56.3 | 74.9 | 98.4 | 74.9 | 74.3 | 74.9 | 83.8 | 70.7 | 98.4 |
| asymmetric 6 dB | 0.0 | 0.0 | 0.9 | 53.3 | 97.8 | 53.3 | 53.3 | 53.3 | 97.8 | 0.0 | 97.8 |
| asymmetric, shadowed | 55.7 | 47.5 | 62.9 | 71.2 | 81.7 | 68.3 | 68.2 | 68.2 | 76.7 | 56.6 | 81.8 |
| shadowing 6 dB | 71.0 | 66.9 | 74.9 | 79.0 | 84.3 | 77.2 | 75.9 | 76.9 | 79.7 | 75.0 | 84.3 |
| slow fading 1 Hz | 50.0 | 45.3 | 56.9 | 65.3 | 73.5 | 65.3 | 65.2 | 65.3 | 73.5 | 50.3 | 73.6 |
| fast fading 10 Hz | 15.6 | 6.7 | 39.0 | 73.0 | 82.5 | 73.0 | 73.0 | 73.0 | 82.5 | 16.5 | 83.0 |
| burst losses | 73.2 | 73.2 | 73.3 | 73.5 | 73.4 | 73.5 | 73.5 | 73.5 | 73.4 | 73.2 | 73.5 |
| interference 7 s in 35 s | 74.3 | 74.3 | 74.3 | 74.4 | 74.4 | 74.4 | 74.4 | 74.4 | 74.3 | 74.3 | 74.4 |
| random interference at one end | 71.1 | 70.8 | 72.1 | 84.5 | 99.2 | 80.5 | 80.5 | 80.5 | 90.0 | 71.3 | 99.2 |
| frequency offset 1200 Hz | 23.0 | 0.6 | 85.6 | 97.2 | 99.1 | 97.2 | 97.2 | 97.2 | 97.5 | 97.2 | 99.1 |
| clock mismatch 50 ppm | 74.7 | 14.2 | 91.9 | 99.4 | 99.5 | 99.4 | 99.4 | 99.4 | 99.4 | 99.4 | 99.5 |
| missing feedback 50 % | 72.3 | 68.1 | 76.2 | 80.0 | 85.5 | 78.9 | 77.8 | 78.7 | 81.9 | 76.2 | 85.5 |
| missing feedback 100 % | 72.1 | 68.1 | 75.3 | 79.2 | 84.6 | 79.2 | 79.2 | 79.2 | 84.6 | 75.4 | 84.6 |
| delayed feedback | 68.7 | 64.2 | 73.0 | 78.0 | 84.0 | 76.3 | 74.9 | 75.6 | 79.5 | 73.6 | 84.0 |
| corrupted feedback 20 % | 71.2 | 66.7 | 75.2 | 79.9 | 85.6 | 78.1 | 76.6 | 77.8 | 80.5 | 75.6 | 85.6 |
| simultaneous changes | 47.3 | 47.3 | 48.8 | 77.1 | 98.5 | 74.0 | 70.3 | 73.8 | 89.5 | 71.4 | 98.5 |
| reboot of either radio | 95.2 | 95.2 | 95.2 | 95.2 | 95.2 | 95.2 | 95.2 | 95.2 | 95.2 | 95.2 | 95.2 |
| long silence, then PTT | 55.8 | 55.8 | 59.6 | 84.0 | 99.0 | 84.0 | 84.0 | 84.0 | 99.0 | 84.0 | 99.0 |
| complete loss and recovery | 78.1 | 78.1 | 78.1 | 78.1 | 78.1 | 78.1 | 78.1 | 78.1 | 78.1 | 78.1 | 78.1 |
| one direction dead | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| one FP3 peer | 81.5 | 77.9 | 0.0 | 0.0 | 0.0 | 79.7 | 79.7 | 79.7 | 79.7 | 79.8 |  |

## A turn and its answer both usable, %

| Scenario | fixed HD | fixed Standard | fixed strong-code 3200 | fixed long range | fixed Codec2 1600 | A symmetric | B directional | C hybrid | B, three modes | own signal only | oracle (raw) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| strong static | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| weak static | 0.0 | 0.0 | 12.7 | 62.7 | 97.8 | 62.7 | 62.7 | 62.7 | 97.8 | 62.7 | 97.8 |
| very weak static | 0.0 | 0.0 | 0.0 | 0.0 | 72.9 | 0.0 | 0.0 | 0.0 | 72.9 | 0.0 | 72.9 |
| gradual separation | 52.7 | 47.6 | 58.2 | 65.4 | 74.2 | 62.8 | 61.5 | 62.5 | 66.6 | 64.9 | 74.2 |
| threshold oscillation | 32.0 | 18.4 | 43.9 | 64.4 | 97.2 | 64.3 | 63.4 | 64.3 | 75.7 | 60.2 | 97.3 |
| asymmetric 6 dB | 0.0 | 0.0 | 0.8 | 53.0 | 97.7 | 53.0 | 53.0 | 53.0 | 97.7 | 0.0 | 97.7 |
| asymmetric, shadowed | 56.0 | 48.0 | 63.1 | 71.2 | 81.6 | 68.4 | 68.0 | 68.2 | 76.0 | 56.9 | 81.6 |
| shadowing 6 dB | 63.1 | 58.4 | 67.9 | 72.6 | 79.1 | 70.1 | 68.4 | 69.5 | 72.9 | 67.0 | 79.2 |
| slow fading 1 Hz | 41.2 | 36.7 | 48.0 | 56.4 | 65.1 | 56.4 | 56.3 | 56.4 | 65.0 | 41.3 | 65.2 |
| fast fading 10 Hz | 9.6 | 2.6 | 30.8 | 65.5 | 76.4 | 65.5 | 65.5 | 65.5 | 76.4 | 9.7 | 77.1 |
| burst losses | 64.2 | 64.1 | 64.3 | 64.4 | 64.3 | 64.4 | 64.4 | 64.4 | 64.3 | 64.2 | 64.4 |
| interference 7 s in 35 s | 59.8 | 59.8 | 59.8 | 59.8 | 59.9 | 59.8 | 59.8 | 59.8 | 59.9 | 59.8 | 59.9 |
| random interference at one end | 70.5 | 70.2 | 71.6 | 84.0 | 99.1 | 80.0 | 80.0 | 80.0 | 89.9 | 70.6 | 99.1 |
| frequency offset 1200 Hz | 14.4 | 0.0 | 79.7 | 95.7 | 98.6 | 95.7 | 95.7 | 95.7 | 96.2 | 95.7 | 98.6 |
| clock mismatch 50 ppm | 66.2 | 7.8 | 87.8 | 99.2 | 99.4 | 99.2 | 99.2 | 99.2 | 99.2 | 99.2 | 99.4 |
| missing feedback 50 % | 65.9 | 61.0 | 70.1 | 74.7 | 81.2 | 73.0 | 71.6 | 72.9 | 76.3 | 69.4 | 81.2 |
| missing feedback 100 % | 65.2 | 60.5 | 69.3 | 74.2 | 80.7 | 74.2 | 74.2 | 74.2 | 80.7 | 68.6 | 80.7 |
| delayed feedback | 61.1 | 55.7 | 65.8 | 71.5 | 79.4 | 69.4 | 67.6 | 68.4 | 73.0 | 65.3 | 79.5 |
| corrupted feedback 20 % | 63.8 | 58.2 | 68.9 | 74.3 | 81.7 | 71.8 | 70.1 | 71.3 | 74.6 | 68.1 | 81.7 |
| simultaneous changes | 41.9 | 41.8 | 42.7 | 70.3 | 97.6 | 66.0 | 61.2 | 65.8 | 84.9 | 62.3 | 97.6 |
| reboot of either radio | 93.8 | 93.8 | 93.8 | 93.8 | 93.8 | 93.8 | 93.8 | 93.8 | 93.8 | 93.8 | 93.8 |
| long silence, then PTT | 51.3 | 51.2 | 53.6 | 79.9 | 98.7 | 79.9 | 79.9 | 79.9 | 98.7 | 79.9 | 98.7 |
| complete loss and recovery | 78.3 | 78.3 | 78.3 | 78.3 | 78.3 | 78.3 | 78.3 | 78.3 | 78.3 | 78.3 | 78.3 |
| one direction dead | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| one FP3 peer | 76.7 | 72.7 | 0.0 | 0.0 | 0.0 | 75.4 | 75.4 | 75.4 | 75.4 | 75.5 |  |

## Usable time weighted by the codec's machine word accuracy (HD = 100), %

| Scenario | fixed HD | fixed Standard | fixed strong-code 3200 | fixed long range | fixed Codec2 1600 | A symmetric | B directional | C hybrid | B, three modes | own signal only | oracle (raw) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| strong static | 100.0 | 81.2 | 81.2 | 66.1 | 28.4 | 98.0 | 98.0 | 98.0 | 93.8 | 99.5 | 100.0 |
| weak static | 0.1 | 0.0 | 17.6 | 48.1 | 28.1 | 48.1 | 48.1 | 48.1 | 28.1 | 48.1 | 31.8 |
| very weak static | 0.0 | 0.0 | 0.0 | 0.4 | 23.2 | 0.4 | 0.4 | 0.4 | 23.2 | 0.4 | 23.2 |
| gradual separation | 55.7 | 40.9 | 49.9 | 45.0 | 21.6 | 59.2 | 58.8 | 59.2 | 54.3 | 60.6 | 61.6 |
| threshold oscillation | 46.9 | 26.5 | 47.8 | 50.8 | 28.0 | 50.8 | 50.5 | 50.8 | 28.1 | 54.3 | 58.4 |
| asymmetric 6 dB | 50.5 | 41.0 | 41.4 | 50.8 | 28.1 | 50.8 | 66.9 | 66.4 | 60.9 | 33.4 | 64.5 |
| asymmetric, shadowed | 75.6 | 57.3 | 65.0 | 56.0 | 25.7 | 62.0 | 70.8 | 69.0 | 61.1 | 67.7 | 75.0 |
| shadowing 6 dB | 72.8 | 55.8 | 62.3 | 53.2 | 24.3 | 62.6 | 63.8 | 63.2 | 50.4 | 70.8 | 69.3 |
| slow fading 1 Hz | 52.0 | 38.6 | 47.9 | 44.3 | 21.2 | 44.3 | 44.3 | 44.3 | 21.4 | 51.9 | 38.0 |
| fast fading 10 Hz | 18.0 | 6.7 | 34.1 | 49.8 | 23.9 | 49.8 | 49.8 | 49.8 | 23.9 | 18.5 | 38.4 |
| burst losses | 74.9 | 60.8 | 60.9 | 49.6 | 21.2 | 49.7 | 50.8 | 50.1 | 22.8 | 74.1 | 74.6 |
| interference 7 s in 35 s | 77.5 | 63.0 | 63.0 | 51.3 | 22.0 | 52.0 | 57.5 | 55.0 | 33.0 | 75.7 | 77.4 |
| random interference at one end | 85.4 | 69.3 | 69.8 | 60.9 | 28.2 | 67.7 | 79.0 | 76.7 | 68.6 | 81.1 | 83.6 |
| frequency offset 1200 Hz | 24.7 | 0.7 | 70.5 | 64.6 | 28.2 | 64.6 | 64.6 | 64.6 | 58.3 | 64.6 | 60.7 |
| clock mismatch 50 ppm | 75.8 | 12.6 | 75.3 | 65.8 | 28.3 | 65.8 | 65.8 | 65.8 | 61.5 | 65.8 | 70.1 |
| missing feedback 50 % | 74.6 | 57.4 | 63.4 | 54.1 | 24.6 | 62.1 | 63.1 | 62.4 | 46.0 | 72.4 | 71.7 |
| missing feedback 100 % | 74.2 | 57.0 | 63.0 | 53.8 | 24.5 | 53.8 | 53.8 | 53.8 | 24.5 | 71.7 | 71.2 |
| delayed feedback | 71.2 | 54.0 | 61.1 | 52.9 | 24.4 | 59.2 | 61.1 | 60.2 | 44.4 | 69.0 | 68.0 |
| corrupted feedback 20 % | 74.0 | 56.3 | 63.4 | 54.6 | 24.9 | 62.9 | 64.2 | 63.4 | 49.7 | 71.7 | 70.3 |
| simultaneous changes | 49.6 | 40.2 | 41.4 | 52.0 | 28.1 | 55.4 | 53.0 | 55.3 | 35.3 | 62.9 | 60.5 |
| reboot of either radio | 96.4 | 78.3 | 78.3 | 63.7 | 27.3 | 90.2 | 91.2 | 90.3 | 82.8 | 95.7 | 96.4 |
| long silence, then PTT | 59.7 | 48.4 | 51.2 | 56.9 | 28.2 | 63.4 | 63.4 | 63.4 | 35.5 | 73.2 | 71.0 |
| complete loss and recovery | 79.5 | 64.6 | 64.6 | 52.5 | 22.5 | 75.3 | 75.3 | 75.3 | 66.7 | 78.6 | 79.5 |
| one direction dead | 50.1 | 40.7 | 40.7 | 33.1 | 14.2 | 33.1 | 33.1 | 33.1 | 14.2 | 33.1 | 50.1 |
| one FP3 peer | 83.6 | 73.4 | 41.2 | 41.2 | 41.2 | 82.1 | 82.1 | 82.1 | 82.1 | 82.2 |  |

## Architecture B in detail

| Scenario | frames lost % | longest gap s | late opening s | turns unheard % | changes/min | bounces/min | HD too often % | HD too seldom % |
|---|---|---|---|---|---|---|---|---|
| strong static | 0.0 | 0.04 | 0.00 | 0.00 | 0.20 | 0.00 | 0.00 | 5.90 |
| weak static | 7.3 | 0.32 | 0.02 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| very weak static | 32.4 | 0.92 | 0.11 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| gradual separation | 24.6 | 12.00 | 0.19 | 12.18 | 0.44 | 0.01 | 5.91 | 7.41 |
| threshold oscillation | 6.3 | 1.48 | 0.02 | 0.00 | 0.17 | 0.08 | 1.34 | 32.60 |
| asymmetric 6 dB | 5.1 | 0.48 | 0.01 | 0.00 | 0.10 | 0.00 | 0.00 | 3.02 |
| asymmetric, shadowed | 11.5 | 12.00 | 0.15 | 2.48 | 0.91 | 0.13 | 9.45 | 19.79 |
| shadowing 6 dB | 16.6 | 12.00 | 0.22 | 5.40 | 1.42 | 0.16 | 15.11 | 27.66 |
| slow fading 1 Hz | 8.2 | 1.08 | 0.02 | 0.00 | 0.01 | 0.01 | 0.07 | 3.53 |
| fast fading 10 Hz | 6.8 | 0.24 | 0.01 | 0.00 | 0.00 | 0.00 | 0.00 | 0.07 |
| burst losses | 8.5 | 1.20 | 0.02 | 0.00 | 0.47 | 0.16 | 3.63 | 22.44 |
| interference 7 s in 35 s | 20.2 | 7.08 | 0.57 | 3.14 | 1.46 | 0.32 | 11.42 | 47.51 |
| random interference at one end | 3.8 | 1.12 | 0.01 | 0.00 | 1.00 | 0.22 | 6.61 | 22.84 |
| frequency offset 1200 Hz | 2.5 | 0.16 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.22 |
| clock mismatch 50 ppm | 1.3 | 0.16 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 22.82 |
| missing feedback 50 % | 14.7 | 12.00 | 0.21 | 4.49 | 1.35 | 0.19 | 10.24 | 35.26 |
| missing feedback 100 % | 13.4 | 12.00 | 0.22 | 3.98 | 0.00 | 0.00 | 0.00 | 62.29 |
| delayed feedback | 16.5 | 12.00 | 0.26 | 4.09 | 1.35 | 0.20 | 15.02 | 32.45 |
| corrupted feedback 20 % | 14.2 | 12.00 | 0.22 | 3.37 | 1.36 | 0.15 | 13.92 | 30.54 |
| simultaneous changes | 9.9 | 1.00 | 0.02 | 0.00 | 1.83 | 0.14 | 14.05 | 29.80 |
| reboot of either radio | 3.4 | 10.00 | 0.11 | 0.96 | 1.00 | 0.16 | 3.85 | 15.01 |
| long silence, then PTT | 3.4 | 0.36 | 0.01 | 0.00 | 0.81 | 0.23 | 0.00 | 39.35 |
| complete loss and recovery | 20.4 | 12.00 | 0.07 | 18.54 | 0.60 | 0.00 | 6.78 | 11.88 |
| one direction dead | 49.9 | 12.00 | 0.00 | 49.61 | 0.00 | 0.00 | 0.00 | 50.39 |
| one FP3 peer | 11.5 | 12.00 | 0.12 | 3.07 | 0.10 | 0.00 | 27.04 | 1.17 |

## Text (80 bytes) and position (22 bytes): delivered / confirmed, %

Four tries. FP3: 18-byte frames, one copy a try. Robust: 7-byte frames, four copies a try, soft values kept.

| Scenario | way | text FP3 | text robust | position FP3 | position robust |
|---|---|---|---|---|---|
| strong static | AB | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| strong static | BA | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| weak static | AB | 85 / 78 | 100 / 100 | 90 / 87 | 100 / 100 |
| weak static | BA | 81 / 79 | 100 / 100 | 91 / 89 | 100 / 100 |
| very weak static | AB | 0 / 0 | 100 / 100 | 1 / 0 | 100 / 100 |
| very weak static | BA | 0 / 0 | 100 / 100 | 1 / 0 | 100 / 100 |
| gradual separation | AB | 76 / 75 | 99 / 98 | 77 / 77 | 100 / 99 |
| gradual separation | BA | 71 / 70 | 99 / 98 | 75 / 75 | 100 / 99 |
| threshold oscillation | AB | 77 / 75 | 100 / 100 | 79 / 77 | 100 / 100 |
| threshold oscillation | BA | 77 / 75 | 100 / 100 | 82 / 79 | 100 / 100 |
| asymmetric 6 dB | AB | 100 / 97 | 100 / 100 | 100 / 96 | 100 / 100 |
| asymmetric 6 dB | BA | 35 / 35 | 100 / 100 | 56 / 56 | 100 / 100 |
| asymmetric, shadowed | AB | 98 / 85 | 100 / 98 | 99 / 82 | 100 / 97 |
| asymmetric, shadowed | BA | 77 / 77 | 98 / 98 | 79 / 79 | 100 / 100 |
| shadowing 6 dB | AB | 86 / 85 | 97 / 97 | 89 / 88 | 100 / 99 |
| shadowing 6 dB | BA | 82 / 82 | 97 / 96 | 85 / 85 | 98 / 96 |
| slow fading 1 Hz | AB | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| slow fading 1 Hz | BA | 99 / 99 | 100 / 100 | 100 / 99 | 100 / 100 |
| fast fading 10 Hz | AB | 100 / 100 | 100 / 100 | 99 / 99 | 100 / 100 |
| fast fading 10 Hz | BA | 99 / 99 | 100 / 100 | 100 / 100 | 100 / 100 |
| burst losses | AB | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| burst losses | BA | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| interference 7 s in 35 s | AB | 90 / 89 | 100 / 100 | 87 / 86 | 100 / 99 |
| interference 7 s in 35 s | BA | 95 / 95 | 100 / 100 | 88 / 86 | 100 / 98 |
| random interference at one end | AB | 90 / 90 | 100 / 100 | 89 / 89 | 100 / 100 |
| random interference at one end | BA | 100 / 99 | 100 / 100 | 100 / 99 | 100 / 100 |
| frequency offset 1200 Hz | AB | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| frequency offset 1200 Hz | BA | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| clock mismatch 50 ppm | AB | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| clock mismatch 50 ppm | BA | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| missing feedback 50 % | AB | 86 / 86 | 97 / 96 | 87 / 86 | 98 / 98 |
| missing feedback 50 % | BA | 86 / 85 | 98 / 98 | 86 / 85 | 100 / 98 |
| missing feedback 100 % | AB | 84 / 83 | 97 / 96 | 88 / 88 | 98 / 97 |
| missing feedback 100 % | BA | 85 / 85 | 99 / 98 | 88 / 88 | 98 / 98 |
| delayed feedback | AB | 84 / 83 | 97 / 96 | 90 / 89 | 99 / 99 |
| delayed feedback | BA | 85 / 85 | 100 / 99 | 86 / 86 | 100 / 100 |
| corrupted feedback 20 % | AB | 84 / 84 | 98 / 98 | 91 / 91 | 100 / 100 |
| corrupted feedback 20 % | BA | 91 / 90 | 99 / 99 | 88 / 87 | 99 / 98 |
| simultaneous changes | AB | 79 / 74 | 100 / 100 | 84 / 78 | 100 / 100 |
| simultaneous changes | BA | 75 / 69 | 100 / 100 | 83 / 78 | 100 / 100 |
| reboot of either radio | AB | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| reboot of either radio | BA | 100 / 100 | 100 / 100 | 100 / 100 | 100 / 100 |
| long silence, then PTT | AB | 90 / 86 | 100 / 100 | 92 / 91 | 100 / 100 |
| long silence, then PTT | BA | 84 / 80 | 100 / 100 | 92 / 88 | 100 / 100 |
| complete loss and recovery | AB | 78 / 78 | 78 / 78 | 83 / 83 | 83 / 82 |
| complete loss and recovery | BA | 77 / 77 | 79 / 79 | 74 / 74 | 76 / 75 |
| one direction dead | AB | 100 / 0 | 100 / 0 | 100 / 0 | 100 / 0 |
| one direction dead | BA | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| one FP3 peer | AB | 90 / 90 | 100 / 100 | 94 / 94 | 100 / 100 |
| one FP3 peer | BA | 92 / 92 | 100 / 99 | 92 / 91 | 100 / 100 |
