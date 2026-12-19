# Firmware-generated reliable-messaging vectors (HOST SIMULATION, offline)

`gen_reliable_vectors.c` runs the real firmware messenger (`firmware/apps/m17l_msgr.c`, `m17l_vd.c`, built with
`-DM17L_RELIABLE=1`) as sender A and receiver B on a scripted air and prints every M17 packet either radio would send.
Nothing is transmitted and firmware is not modified. `firmware_reliable_vectors.json` is its committed output; the SDR test
`sdr/tests/test_firmware_vectors.py` encodes each packet as synthetic IQ and decodes it with the SDR modem.

```bash
gcc -std=c11 -DM17L_RELIABLE=1 -Ifirmware/apps -o /tmp/genrel sdr/tests/firmware_vectors/gen_reliable_vectors.c \
    firmware/apps/m17l_msgr.c firmware/apps/m17l_vd.c firmware/apps/m17l_quick.c firmware/apps/m17l_lq.c
/tmp/genrel > sdr/tests/firmware_vectors/firmware_reliable_vectors.json
```

Round 6 (PR #45/#46 merged): the generator also runs the host-owned scenarios (`m17l_msgr_set_host_owner`) and writes a top-level
`counters` object (retries, receipts sent, `ack_host_owned`, inbox) per scenario. The original 14 packets are unchanged on develop.
The ownership tests are in `sdr/tests/test_firmware_vectors.py` and `sdr/tests/offline_integration/test_gateway_round6.py`.
