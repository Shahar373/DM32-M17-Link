# The `m17link-preview` profile in RC1 (SOURCE REVIEW, BUILD)

```sh
m17link-preview) echo "$(vars m17link-lean | sed 's/CONFIG_M17LINK_HOME=4/CONFIG_M17LINK_HOME=6/') CONFIG_M17LINK_MSG_V2=y \
CONFIG_M17LINK_PREVIEW_MENU=y ${M17LINK_PREVIEW_BOOT-CONFIG_M17LINK_BOOT=1}\
${M17LINK_PREVIEW_RC1-" CONFIG_M17LINK_AUDIO_TEST=3 CONFIG_M17LINK_AUDIO_TEST_POOL=8192 CONFIG_M17LINK_DEVDIAG=2 M17LINK_PROFILE=m17link-preview"}\
${M17LINK_PREVIEW_EXTRA:+ $M17LINK_PREVIEW_EXTRA}" ;;
```

| Switch | RC1 value | Meaning |
|---|---|---|
| base | `m17link-lean` | M17, analog, DMR, GPS, crash reporting, KISS, TX guard, 1600, Hebrew, stack diagnostics as Lean |
| `CONFIG_M17LINK_HOME` | 6 | Home E.3 |
| `CONFIG_M17LINK_MSG_V2` | y | Messenger V2 (Chats) |
| `CONFIG_M17LINK_PREVIEW_MENU` | y | the Phase 25B M17 screen on Hub 8 |
| `CONFIG_M17LINK_BOOT` | 1 | boot screen A (`M17LINK_PREVIEW_BOOT=` turns it off) |
| `CONFIG_M17LINK_AUDIO_TEST` | **3** | meter, original, Codec 2 3200 and 1600, playback, statistics |
| `CONFIG_M17LINK_AUDIO_TEST_POOL` | **8192** | the recording pool (static .bss) |
| `CONFIG_M17LINK_DEVDIAG` | **2** | full diagnostics (sections 50–53, Device info) |
| `M17LINK_PROFILE` | m17link-preview | the name Device info and the collector report |
| limiter | 28000 (unchanged) | production limiter not touched |

- `M17LINK_PREVIEW_RC1=` (empty) builds the Phase 25B Preview (configuration A).
- `M17LINK_PREVIEW_EXTRA="…"` appends switches for evaluation builds (configurations B, C, E, F use the RC1 switch
  set and this variable; see `tools/phase27a/rc1_matrix.py`).
- No other profile changed: `tests/preview/test_preview_profile.py::test_other_profiles_have_no_audio_test_or_diagnostics`
  and the narrowed Phase 22C test check every profile.
- The Preview is not promoted to daily or Lean.
