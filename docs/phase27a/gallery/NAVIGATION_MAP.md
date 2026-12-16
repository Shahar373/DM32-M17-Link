# Preview 1 RC1: navigation map (SIMULATION)

Every sequence starts on the home screen of an M17 channel. Keys: **OK** opens the Hub, digits pick a row by number, **Back** goes one screen back, **held Back** returns to the home from anywhere. Checked by `tests/preview/test_rc1_sim.py` and the gallery generator (`tools/phase27a/make_gallery.py`).

| Screen | Keys from the home | Back | Simulator screen name |
|---|---|---|---|
| M17 screen | OK 8 | Back → home | `m17p-menu` |
| Audio Test | OK 8 8 | Back → M17 screen (Back ×3 → home) | `m17a-atest` |
| Level meter | OK 8 8, OK | OK stops; Back → Audio Test | `m17a-atest-run` |
| Record, original | OK 8 8, Down, OK | OK stops; PTT stops and wipes | `m17a-atest-run` |
| Record, Codec 2 3200 | OK 8 8, Down ×2, OK | as above | `m17a-atest-run` |
| Record, Codec 2 1600 | OK 8 8, Down ×3, OK | as above | `m17a-atest-run` |
| Play the recording | (after a recording) Back, Down ×2, OK | OK stops; Back | `m17a-atest-run` |
| Statistics | OK 8 8, last rows | Back | `m17a-atest` |
| Device info | OK 8 9 | Back → M17 screen | `m17d-info` |
| Chats | OK 8 1 | Back | Messenger V2 |
| M17 Apps & Link (no Audio Test row in Preview) | OK 8 7 | Back | `m17link` |

Leaving the Audio Test in any way (Back, held Back, PTT, a received call) stops it and wipes the recording; nothing is transmitted by the test. The rows are listed only when the module is linked in the image.
