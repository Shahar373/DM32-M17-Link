<!-- SPDX-License-Identifier: MIT -->
# Next hardware test: C1a breakdown (Session 2)

Status: **BUILD_VERIFIED + HOST_VERIFIED only.** Nothing in this file has run on a radio. Every number below that
is not marked "expected" must come from the radio.

Goal: find out **why** the 1600 decode peaks reached 2,019,202 and 1,543,421 ticks (24.0 and 18.4 ms at 84 MHz)
while the mean was about 1.21 M ticks (14.4 ms). Two images answer two questions:

| Image | Question it answers |
|---|---|
| `m17link-c1a` | Is the peak time the decoder's own, or time other tasks took inside the half (preemption)? Which task? Is the counter really 84 MHz? |
| `m17link-c1a-ramfft` | With the FFT (about half the decode) running from RAM instead of flash, does the decode's own time drop? (flash cache hypothesis) |

No RF is needed for any step here. TX inhibit stays **on**, the dummy load stays fitted, 3200 stays the voice codec.

## 1. What to build (Linux or WSL)

Exact commit: **`fef59f1`** on branch `claude/gracious-curie-y7kgt7`. The image hash depends on the commit (the build
stamps the commit's time), so build exactly this commit, not the branch head. Two builds of `m17link-c1a` at this commit gave the same hash (checked).

```bash
git fetch origin claude/gracious-curie-y7kgt7
```

```bash
git checkout --detach fef59f1
```

```bash
firmware/scripts/fetch_radiofoundry.sh && firmware/scripts/fetch_toolchain.sh
```

If `firmware/_work/pr` was built before with another overlay set, reset it first (the build says so if needed):

```bash
git -C firmware/_work/pr checkout -- . && git -C firmware/_work/pr clean -fdx
```

```bash
firmware/scripts/build_profiles.sh m17link-c1a m17link-c1a-ramfft
```

Expected (pass only if every line matches):

| Profile | Flash | RAM | SHA-256 of `rfoundry_dm32.bin` |
|---|---|---|---|
| `m17link-c1a` | 664,244 B (73.71 %) | 182,136 B (86.13 %) | `c03fd29a6761bf9e351bdc2fa01f7558cf1f3a1d9a439b5e80ea0d99294f976e` |
| `m17link-c1a-ramfft` | 664,240 B (73.71 %) | 86.68 % | `2dc9f39742944781ca94d240e24b5296ea4ea5f1905eb07e47f0089bafe8f0b1` |

Also expected: `RX+TX image, TX guard linked, no RAM-stub entry: OK`, `Codec 2 1600 decoder and encoder linked: OK`,
`M17 KISS TNC linked into the image: OK`, and for the second image `MBE FFT runs from RAM (.ramfunc): OK`. The one
compiler warning (`m17l_rf_glue.c:306 -Wformat-truncation`) is old and known.

**Stop** if a hash differs: report the build log; do not install.

The matching debug client is the one the overlays patched, `firmware/_work/pr/tools/rfoundry_debug.py`
(SHA-256 `972eb34a013e2e5f1d5c9db43a50adb3feda0190d764d71f97aeb70e8059d860`). An older client does not know the
`m17_c16` section. Copy it and both images to the lab PC:

| From (WSL) | To (Windows) |
|---|---|
| `firmware/_work/pr/build/m17link-m17link-c1a/rfoundry_dm32.bin` | `C:\dm32\m17link\c1a\rfoundry_dm32.bin` |
| `firmware/_work/pr/build/m17link-m17link-c1a-ramfft/rfoundry_dm32.bin` | `C:\dm32\m17link\c1a-ramfft\rfoundry_dm32.bin` |
| `firmware/_work/pr/tools/rfoundry_debug.py` | `C:\dm32\m17link\tools-fef59f1\rfoundry_debug.py` |

These images link c2fx: local test builds only, not for distribution ([LICENSES.md](../LICENSES.md)).

## 2. Install **[APPROVAL]** (image A: `m17link-c1a`)

As HW2 of [OPERATOR_VALIDATION.md](../release/OPERATOR_VALIDATION.md), with this image. Merge, check, write, read
back:

```powershell
py C:\dm32\RadioFoundry-m17\tools\hrc7000_codec.py --board dm32 --stock C:\dm32\stock\DM32_NRF_049_20251017.bin --image C:\dm32\m17link\c1a\rfoundry_dm32.bin -o C:\dm32\m17link\c1a_codec.bin
```

```powershell
C:\m17link\M17Link-alpha-0.2\tools\preflight.bat --rxtx --merged C:\dm32\m17link\c1a_codec.bin
```

Expected `RESULT: GO`; the `licence` WARN (c2fx linked, local build only) is expected.

Radio off, battery charged, cable in, dummy load fitted, nobody touches PTT. Then, **with the owner's approval** (step 2.4 of HW2):

```powershell
py C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32\m17link\c1a_codec.bin
```

Switch on when it asks. Expect "Written and verified by CRC". Then read back and compare (HW2 steps 2.5 to 2.7,
read only), with this file instead of `m17link_novoice_codec.bin`. Exit 2: nothing written, read the reason and stop.
Exit 3: interrupted; radio off and run the same command again. If anything else fails, do not power-cycle repeatedly:
[RECOVERY.md](../hardware/RECOVERY.md).

First boot: home screen within about 5 s; **switch TX inhibit on with the keypad** before anything else.

## 3. Measure (Windows PowerShell, Studio and every other COM4 user closed)

### 3.0 One command (cycle 2 kit, recommended)

Windows 11, Python 3.12 (`py`), CH340 cable on COM4. The kit is two host scripts from the branch head
(`tools/diagnostics/hw_collect.py` and `tools/diagnostics/c1a_report.py`, copied together to
`C:\dm32\m17link\kit\`). They run on the PC only: **the images stay the ones built at `fef59f1`** above (the
message, quick reply and link quality work of cycle 2 is not in them, on purpose). The collector sends only an
allowlist of read-only debug requests (version, tasks cpu, view tasks/tasks_cpu/watchdog/m17link/m17_c16/m17_cal/air,
m17 bench): it **never transmits, never flashes, never writes a setting and never resets the radio**, and it refuses
anything else before a process starts. See the plan without touching the radio:

```powershell
py C:\dm32\m17link\kit\hw_collect.py plan
```

Image A installed, TX inhibit on, an M17 channel selected, receive only, idle for 1 minute after boot:

```powershell
py C:\dm32\m17link\kit\hw_collect.py collect --port COM4 --client C:\dm32\m17link\tools-fef59f1\rfoundry_debug.py --label A --sha256 c03fd29a6761bf9e351bdc2fa01f7558cf1f3a1d9a439b5e80ea0d99294f976e --out C:\dm32\m17link\results\A
```

It takes about two minutes: version, tasks cpu, tasks, **five benches 10 s apart**, tasks again, tasks cpu again,
watchdog, m17link, m17_c16, air. `results\A` then holds one file per request, `collect.json` (requests, exit codes,
times, SHA-256 of each file), `stats.md` (mean/min/max/stdev of every numeric bench key over the five runs) and
`summary.md` (`c1a_report.py` over the files). Exit 0: every request answered; 1: look at `collect.json`; 2: bad
input (wrong port name, wrong client path, bad hash), nothing was sent.

After image B (section 4), the same command with `--label B`, image B's hash and `--out ...\results\B`, then:

```powershell
py C:\dm32\m17link\kit\hw_collect.py compare C:\dm32\m17link\results\A C:\dm32\m17link\results\B -o C:\dm32\m17link\results\A_vs_B.md
```

The `dmr` soft-modem task's load during M17 reception shows in `cpu_before.txt`/`cpu_after.txt` (its CPU share)
and in the benches' `c16.steal_by` (RTOS_TIMING_AUDIT.md section 7). `air.txt` prints `air.rx_work_us` only while the
debug link's own air bench session is open, so on a normal M17 channel it is expected without those two keys. Send
back the whole `results` folder. The manual steps below give the same files.

### 3.1 By hand

```powershell
cd C:\dm32\m17link\tools-fef59f1
```

```powershell
py .\rfoundry_debug.py --port COM4 version
```

Expected: revision `56417e3e` (RadioFoundry PR tree). Then, on an M17 channel, receive only, nothing transmitting
nearby, idle for 1 minute after boot:

```powershell
py .\rfoundry_debug.py --port COM4 tasks cpu --window 2 | Tee-Object A_cpu.txt
```

```powershell
py .\rfoundry_debug.py --port COM4 view --section tasks | Tee-Object A_tasks0.txt
```

Run the bench **five** times, 10 s apart, one file each (each run takes a few seconds; the radio keeps receiving):

```powershell
1..5 | ForEach-Object { py .\rfoundry_debug.py --port COM4 m17 bench | Tee-Object "A_bench$_.txt"; Start-Sleep 10 }
```

```powershell
py .\rfoundry_debug.py --port COM4 view --section tasks | Tee-Object A_tasks1.txt
```

```powershell
py .\rfoundry_debug.py --port COM4 view --section watchdog | Tee-Object A_watchdog.txt
```

```powershell
py .\rfoundry_debug.py --port COM4 view --section m17link | Tee-Object A_m17link.txt
```

Each `A_bench*.txt` must contain the `c16.` keys and no `truncated=1`. If it shows `truncated=1` or the client stops
with "lacks", stop and send the file: that is a firmware/client mismatch.

### Fields to record (per run)

| Key | Meaning | Expected / note |
|---|---|---|
| `c2.c1600_dec_crc` | first decoded half's CRC | **must be `0xdf13a4ab`** |
| `c2.c1600_dec_cycles`, `c2.c1600_dec_mean` | scheduled peak and mean per half (the C1a gate) | gate: peak < 20 ms less the agreed margin (default 20 % = 16 ms = 1,344,000 ticks at 84 MHz) |
| `c16.cyc_ms` | counter ticks per ms, measured against the µs clock | about 84,000 (84 MHz). Report the value |
| `c16.own_max`, `c16.own_mean` | the decode's own time (other tasks' time removed; interrupts still in) | the key number |
| `c16.stolen_max`, `c16.stolen_sum`, `c16.preempted`, `c16.switches` | time other tasks took inside halves | |
| `c16.steal_longest`, `c16.steal_slice`, `c16.steal_by` | the longest absence, its longest single task run, that task | which task preempts |
| `c16.cold`, `c16.h0_max`, `c16.h1_max` | first half after init; warm first and second halves | cold vs warm |
| `c16.p50`, `c16.p90`, `c16.p95` | percentiles of the 40 halves | |
| `c16.over16`, `c16.over20`, `c16.own_over16`, `c16.miss_run`, `c16.hist` | deadline counts and histogram | |
| `c2.c1600_ns0`, `c2.c1600_ns1` | one frame replayed with the scheduler held | comparison only |
| `c2.dq40`, `c2.env40`, `c2.syn40` | stage split of one frame | comparison only |
| `c2.dec_cycles`, `c2.rfft_cycles`, `c2.rfft_calls`, `c2.irfft_cycles` | the 3200 bench and its FFT cost | A/B comparison |

Report page (one per run, then compare):

```powershell
py C:\path\to\DM32-M17-Link\tools\diagnostics\c1a_report.py A_bench1.txt A_tasks1.txt --sha256 c03fd29a6761bf9e351bdc2fa01f7558cf1f3a1d9a439b5e80ea0d99294f976e -o A_report1.md
```

It keeps the C1a gate on the scheduled peak and adds DIAG rows, including a one-line diagnosis
(own time fits but the peak is preemption, or the decode itself is too slow). If its DIAG row says the measured rate
differs from 84 MHz by more than 2 %, run it again with `--tick-hz` set to that rate and report both.

## 4. Image B: `m17link-c1a-ramfft` **[APPROVAL]**

Same install as section 2 with `C:\dm32\m17link\c1a-ramfft\rfoundry_dm32.bin` (merge to `c1a_ramfft_codec.bin`),
TX inhibit on again after boot, then section 3 with the prefix `B_` instead of `A_`.

## 4a. Optional: TNC status extension (CR-003..006), no RF

With **Remote TX off and TX inhibit on**, on the same cable (COM4, as step 6.1 of
[OPERATOR_VALIDATION.md](../release/OPERATOR_VALIDATION.md)). Close the debug client first. The tool sends only
GET_INFO and GET_STATUS; it never arms and never sends a data frame:

```powershell
py C:\path\to\DM32-M17-Link\tools\diagnostics\tnc_status.py --serial COM4 | Tee-Object A_tnc.txt
```

Expected on `m17link-c1a`: `status_ext=yes`, `status_ext_version=2`, `tx_inhibit=True`, `on_air=False`,
`zero_fill=0`, `tx_completed=0`, `queued=0`, `capacity=8`, `valid_text=zero_fill,on_air/end,queue,inhibit,refusal`,
`channel_can` the CAN of the selected channel, `armed=0`. Anything else: record it, do not try to arm.

## 5. How to read the result

| Observation | Meaning | Next step (Session 2) |
|---|---|---|
| CRC differs from `0xdf13a4ab` | the radio decodes differently from the PC | **stop**, report; 1600 stays off |
| `c16.own_max` < 16 ms and `c2.c1600_dec_cycles` > 16 ms, `c16.steal_by` names a task | the overrun is preemption, not the codec | fix scheduling: the `dmr` soft-modem task shares the audio task's priority 5 with time slicing on ([RTOS_TIMING_AUDIT.md](RTOS_TIMING_AUDIT.md)). No codec change |
| `c16.own_max` > 16 ms in A, clearly lower in B | the decode waits on flash | move the hot kernels to RAM in the product image (RAM budget: [FIRMWARE_MEMORY_AUDIT.md](FIRMWARE_MEMORY_AUDIT.md)) |
| `c16.own_max` > 16 ms in both A and B | the decode is CPU-bound | codec work ([CODEC2_OPTIMIZATION_REPORT.md](CODEC2_OPTIMIZATION_REPORT.md)) |
| `c16.cold` much higher than `c16.h0_max` | start-up state cost | only the first half after init; check C1b's `c1600_late` instead |
| `c16.cyc_ms` far from 84,000 | the tick-to-ms conversion everyone used is wrong | re-evaluate every earlier C1a number with the measured rate |

## 6. Pass, fail, stop

- **Stop immediately** on: a reset loop, the radio keying (it must not: TX inhibit is on and nothing here transmits),
  a CRC mismatch, a hash mismatch, a watchdog reset (`A_watchdog.txt` shows one), or the bench returning REFUSED twice.
- This test has no "pass" of its own: it is a measurement. C1a's pass condition is unchanged
  ([RXTX_OPERATOR_TEST_PLAN.md](../release/RXTX_OPERATOR_TEST_PLAN.md) C1a: CRC and the scheduled peak under the agreed margin).
- After the test: reinstall the image you run day to day (as before, HW2 route), or stay on `m17link-c1a` if asked.

## 7. What to send back

All `A_*.txt`, `B_*.txt` (with `A_tnc.txt` if 4a was run), `A_report*.md`, `B_report*.md`, the two image hashes as `build_profiles.sh` printed them,
the stubtool output of both installs, and anything unexpected in words. Do not edit the text files.
