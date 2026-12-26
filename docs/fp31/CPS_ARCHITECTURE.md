<!-- SPDX-License-Identifier: MIT -->
# Radio configuration (CPS): agreed architecture

Session 7, 2026-12-25, after the coordinator's Phase 3 decisions. For S2 (Studio, reader) and S3 (firmware). It joins S3's
`CPS_AUDIT.md` (`94806081`) and S2's `ADAPTER_CONTRACT.md` (`b33054b1`). Wire and file rules: [SHARED_CONTRACTS](SHARED_CONTRACTS.md) C8, C9.

**Evidence: SOURCE, HOST and BUILD only. No radio was read or written. Real data-flash writes are not enabled anywhere, and no storage is
allocated on a radio.**

## 1. Decided

| Topic | Decision | State |
|---|---|---|
| Reading | S2 may build a reader against simulated firmware and memory | approved; not delivered |
| Physical authorization of writes on the radio | approved as a concept, for both CPS write protocols | nothing in the firmware |
| Identifiers | reserved after a conflict check, section 6 | reserved, **not in use** |
| 256 KiB staging area | simulation and feasibility only | no address of a real radio may be claimed |
| Writing a radio | not approved | refused by every program of ours |
| Remote configuration | future design, section 8 | not started |

## 2. Reading

- Debug link command `0x1C`, operations **0 INFO, 1 SUMS, 2 READ** only. A program that reads must be unable to build another operation.
- Order: lease ([C3](SHARED_CONTRACTS.md)), TX disarmed, INFO, SUMS, READ, SUMS again. Sums that differ mean "changed while reading": no result.
- READ and SUMS that disagree about an unchanged block mean the buffer of ST-02 may be damaged. Report it; never show the data as read.
- The result is `m17link.radio_config` 1. Until S3 freezes it, a consumer refuses an unknown version.
- Secrets are the keys in the settings area, **and** the boot PIN (EE `0x751C`) and the programming password (EE `0x0100`), which are elsewhere. A reader
  blanks and counts them; they are never stored, logged, exported or shown.

## 3. What must survive a round trip

"Round trip" is: read, open in the editor, save, open again, and the blocks that a write **would** contain. The required test compares bytes.

| Data | Rule |
|---|---|
| Native record | the 56 stored bytes (`record`) and the M17 tag (`tag`) are kept. An edit changes only the bytes of the edited field; bits we do not know stay |
| A channel of a kind we do not run (`other`) | kept, not editable, never dropped |
| CTCSS, DCS | kept exactly; DCS keeps normal and inverted apart. No tone is `null`, which is not "0" |
| Power | the stored byte is kept while the user does not change the level, 2 stays 2. A changed level writes only 1, 3, 6, 8 or 10. **A byte above 10 is full power** and is shown as such, with a warning |
| Equal names | allowed by the radio in channels, zones and contacts. References are record numbers. An import keeps both and says so; it never merges, renames or picks one silently. C9's "unique names" is a rule for new entries in the editor, not for what was read |
| Order and empty places | record numbers are identity on the radio. Deleting one entry does not move the others |
| M17 channel | base record and tag belong together, also in a rename |
| Hebrew alias | stays on the computer and is not part of the fingerprint |

## 4. Fingerprint

There is one: `digest` of `m17link.radio_config` 1, defined by S3 (channels, zones, contacts, lists, callsign, radio name, DMR ID). It answers "is this
the configuration I read?". It does not cover settings such as the live VFO, and it is no identity of a radio: two radios can have equal
fingerprints. Before a write **both** are needed: an unchanged `digest`, and unchanged SUMS of each block that would be written.

## 5. Authorization on the radio

**Today any program on the cable can rewrite the codeplug and the radio does not ask.** "Refused" is a rule of our programs only.

Concept: a write session is refused unless the user opened a window on the radio itself. It lives in RAM and closes after 5 minutes, after the
session, or at a restart. Reading is not affected.

Requirements that S7 adds to S3's proposal, each seen in the linked Full and Dedicated images (SOURCE, BUILD):

| # | Requirement | Why |
|---|---|---|
| W-1 | cover **every** way to change the codeplug from the cable: the stock protocol, `0x1C`, and also `CPKV` `0x23` (SET, REMOVE) | `CPKV` writes the settings area directly, which holds the M17 tags with the transmit permission |
| W-2 | open only by a **physical** key press | debug link `KEY` `0x06` and `PTT` `0x07` inject presses from the cable. A window that accepts them is opened by the program it should stop. S3's role design already ignores injected presses |
| W-3 | list what `RADIO` `0x0A`, `STORAGE` `0x0F` and `HWOPT` `0x21` can change permanently, and cover or explain each | not verified yet |
| W-4 | in images with memory access from the cable (`CHIP_MEM`: Full, not Dedicated), state that the gate is no protection against that | peek and poke can go around any gate |
| W-5 | a refusal is its own answer, not silence or "failed" | the user must know what to do |
| W-6 | show on the radio that the window is open, and what was written | otherwise the owner cannot notice misuse |

The gate protects against programs and mistakes. It does not protect against a person who can press the radio's keys, or who installs other firmware.

### Compatibility: qdmr and RadioFoundry's programs

**With the gate, qdmr, RadioFoundry's CPS and any other tool for the stock protocol cannot write until the user opens the window on the radio.** They
do not know this step and will show their own error or a timeout. Reading with them stays as it is. This has to be:

1. written in the release notes and the installation guide, in Hebrew, before an image with the gate is offered;
2. tested with a simulated stock-protocol session: refused before the window, accepted inside it, cut off cleanly when it closes;
3. shown on the radio when such a session is refused: "כתיבת הגדרות חסומה, פתח בתפריט הגדרות";
4. checked once with the real programs on hardware (deferred).

## 6. Reserved identifiers

Checked against the pinned RadioFoundry `56417e3e` and upstream `main` `04ddee39` on 2026-12-25. **Reserved means: nobody else uses it; nobody uses it yet.**

| Identifier | Meaning | Conflict check |
|---|---|---|
| `0x1C` refusal reason **11** | not authorized on the radio | upstream uses 1 to 10. Free, but it is upstream's next number, so check again at every change of the pin |
| `0x1C` INFO answer from **offset 26** | discovery record: own marker, version and length first | upstream's answer ends at 26. The marker is needed so that a later upstream field is not misread as ours |
| in that record: **name encoding** | 0 ASCII, 1 ISO 8859-8 Hebrew | no `GET_INFO` bit is taken |

KISS `last_refusal` is **another list**: there 11 means "stream queue full". No program may use one table for both.

If upstream takes reason 11 or extends INFO, ours moves, not theirs. The host then tells the two apart by the marker, never by the firmware's name.

## 7. Staged and interrupted writes: simulation only

`0xFC0000`–`0xFFFFFF` (256 KiB of the unused native area) may be used **in the simulated flash**. No image that enables it may be built for a radio,
and no manifest may list it as a feature.

| Question for the study | Accept when |
|---|---|
| power cut at every flash operation, staging and commit | always all old or all new; the next start finishes or discards without the host |
| cut again during the recovery itself | the same |
| staging area holds foreign data | left alone; staged writes refused. It must be proven empty or ours before it is erased |
| host silent, window closes, restart during a session | nothing applied, or everything; the radio's own settings can be saved again |
| the host does not hear the final answer | `unknown`; a new read decides. Never `done`, never repeated by itself |
| base record and tag of an M17 channel | applied together |
| older firmware installed afterwards | reads the codeplug as before |

Even a perfect result does not permit a write: every write passes through the shared buffer of [ST-02](ST02_CURRENT_STATE.md), which is not tested on
the radios. There is no rollback on the radio; going back is writing the host's backup. **That is not a way back today:** the backup leaves out the traffic keys and the programming password, and writing it would erase them (S8-14).

## 8. Remote privileged configuration: future work

Changing a radio's configuration, role or transmit permission over the air or through the Gateway is **not designed and not reserved here**. M17 callsigns
are not authenticated, a Telegram account is not the radio's owner, and the radio has no key it could check a signed request with. Needed first: who may
authorize, where that key lives and how it is replaced, protection against replay, a bound time, the consent of the person who holds the radio, and an
audit on the radio. Until then such a request is refused, also with an administrator's token. The Gateway's CPS works on files only.

## 9. Order of work

1. S2: reader on a simulated radio, with the round-trip tests of section 3.
2. S3: prototype of the gate in a separate commit, not in a production profile; W-1 to W-6 as tests; staging study in the simulated flash.
3. S7: S2's reader against S3's **real** firmware code on the simulated flash, not against each side's own simulator.
4. Hardware CPS-H1 to CPS-H3 (reading) after the owner's approval. Writes only after ST-02 and a new decision.
