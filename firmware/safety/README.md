# Firmware safety requirements

1. Default build and power-up state: no host-initiated TX. The radio must confirm arming locally.
2. The `lab-rx-only` profile cannot key at all (overlay 0001; checked in the binary by `build_profiles.sh`).
3. Unchanged and never weakened: RadioFoundry's TOT (180 s), the 2.5 s M17 packet cap, the 200 ms modem watchdog,
   the callsign requirement (`TXDENY_M17_CALL`), and the airband (108–136 MHz) and broadcast RX-only refusals in the
   core and the board.
4. The KISS TNC adds: arming with local confirmation, SRC = own callsign, no encrypted TX, an 80 ms underrun
   watchdog, a maximum duration, bounded queues ([KISS_INTERFACE.md](../../docs/protocol/KISS_INTERFACE.md) §3).
5. `sharedptt` stays enabled: the programming cable's serial line is also the PTT line.
