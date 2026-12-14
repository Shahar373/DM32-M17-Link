# Branch audit (Phase 16.0)

Audit date: 2026-12-14. Read-only: no branch was deleted, rewritten or force-pushed.
Machine-readable data, regenerated with `tools/repo/branch_audit.py`:

- [branch_audit_vs_former_default.json](branch_audit_vs_former_default.json) (reference: the former default branch `claude/stoic-goldberg-go1z0c`)
- [branch_audit_vs_integration.json](branch_audit_vs_integration.json) (reference: `integration/phase-16`)

```bash
gh api 'repos/Shahar373/DM32-M17-Link/pulls?state=all&per_page=100' > /tmp/pulls.json
git fetch origin
python tools/repo/branch_audit.py --reference origin/integration/phase-16 --pulls /tmp/pulls.json
```

## 1. Repository state before Phase 16

| Item | Finding |
|---|---|
| GitHub default branch | `claude/stoic-goldberg-go1z0c` (3177899, a ROADMAP-only commit by the owner) |
| `main` / `develop` | did not exist |
| Tags and releases | none |
| Open PRs | #1 `claude/nice-ramanujan-2zu5nc → codex/c1a-timing` (Phase 8), #2 `claude/eloquent-meitner-ukhjdw → codex/c1a-timing` (draft, Phases 9–12). Both open, neither merged |
| Branch protection | none |
| Submodules | `upstream/m17-conformance` (pinned) |
| Upstream firmware pin | `firmware/upstream.lock`: RadioFoundry main `606f3fe`, PR 1593 `56417e3` (unchanged in Phase 16) |
| Workflows | one, `.github/workflows/ci.yml` (the Session 1 copy is the newest) |
| Working tree | clean; nothing uncommitted or untracked |

### 1.1 Two unrelated histories

The repository holds **two root commits**, so it holds two unrelated histories:

| Root | Line | Branches |
|---|---|---|
| `e43a449` (2026-12-12, "M17Link Core: clean-room M17 2.2.0 …") | Phases 0–8 | `claude/stoic-goldberg-go1z0c` (former default), `claude/gifted-dirac-wcmwbj`, `claude/radio-ui-hebrew`, `claude/gracious-curie-y7kgt7`, `claude/nice-ramanujan-2zu5nc`, `codex/c1a-timing` |
| `300fa87` (2026-12-14, "Gateway: stricter CSP …") | squashed import of Phases 0–10, then Phases 10–15 | the four Phase 12–15 session branches and `claude/friendly-edison-wx0i1p` |

`git merge-base` between the two lines is empty. The Phase 12.1 baseline `5be7a85` is in the newer line only.

Containment check (old tip → `5be7a85`): for every old branch, **no file was deleted** (`git diff --name-status`
shows only `M` and `A`). The 300–340 removed lines per branch are later rewrites of the same code (Phase 9
integrated Sessions 1–3 of Phase 8). The one piece of content that exists only in the old line is the owner's
ROADMAP item "Frequency hopping" (3177899). Phase 16 ported it (commit `afca13d`).

### 1.2 Common baseline of the four sessions

All six merge bases between the four session branches are `5be7a85` ("Record DM32 to RSP1A to Telegram
validation …", the Phase 12.1 hardware-validated baseline). The recorded tips are still the newest commits:

| Session | Branch | Tip | Commits after 5be7a85 | Files changed |
|---|---|---|---|---|
| 1 (Phase 12.2–12.4) | `claude/eloquent-meitner-ukhjdw` | `f1aae5d` | 10 | 135 |
| 2 (Phase 13A, Station Map) | `claude/dreamy-pasteur-3v0ec5` | `059ca04` | 7 | 115 |
| 3 (Phase 14A, Home Station) | `claude/tender-lovelace-jo518r` | `bc7aba7` | 11 | 107 |
| 4 (Phase 15A, memory) | `claude/trusting-dirac-jdzh3t` | `d8a325e` | 10 | 51 |

Only one file is changed by more than one session: `firmware/scripts/build_profiles.sh` (Sessions 1 and 4,
non-overlapping hunks).

## 2. Branch table

"Unique" counts commits reachable from that branch and from no other audited branch, measured after the Phase 16
branches were pushed. "Contained" means the branch head is an ancestor of `integration/phase-16`.

| Branch | HEAD | Merge base with former default | Ahead/behind former default | Merge base with integration | Unique | PR | Scope | Disposition | Archive? | Delete? | Reason |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `claude/stoic-goldberg-go1z0c` | 3177899 | – (is it) | 0/0 | 3177899 | 0 | – | Phases 0–7 + owner ROADMAP items | archive after the default moves to `main` | yes | after owner approval | Contained via the history merge `01bc838`; its unique ROADMAP line ported |
| `claude/gifted-dirac-wcmwbj` | c081445 | 6ee3c5e | 1/16 | c081445 | 0 | – | Phase 8 Session 3, radio UI | archive | yes | after owner approval | Contained; identical to `claude/radio-ui-hebrew` |
| `claude/radio-ui-hebrew` | c081445 | 6ee3c5e | 1/16 | c081445 | 0 | – | duplicate of the above | archive | yes | after owner approval | Same commit as `claude/gifted-dirac-wcmwbj` |
| `claude/gracious-curie-y7kgt7` | 95d3310 | 6ee3c5e | 1/11 | 95d3310 | 0 | – | Phase 8 Session 2, C1a, link quality | archive | yes | after owner approval | Contained |
| `claude/nice-ramanujan-2zu5nc` | aec3eab | 6ee3c5e | 1/15 | aec3eab | 0 | #1 (open) | Phase 8 Session 1, Studio, SDK | archive; close PR #1 as superseded | yes | after owner approval and PR #1 closed | Contained; PR #1 targets a legacy branch |
| `codex/c1a-timing` | 8d7c583 | 6ee3c5e | 1/2 | 8d7c583 | 0 | base of #1, #2 | Phase 8 C1a timing (Codex) | archive | yes | after PRs #1/#2 are closed | Contained; base of two open PRs |
| `claude/eloquent-meitner-ukhjdw` | f1aae5d | none (unrelated) | 61/50 | f1aae5d | 0 | #2 (open, draft) | Session 1, Phases 9–12.4 | historical; close PR #2 as superseded by the Phase 16 PR | yes | after owner approval | Contained in `integration/phase-16` and, after the PR merges, in `develop` |
| `claude/dreamy-pasteur-3v0ec5` | 059ca04 | none | 61/47 | 059ca04 | 0 | – | Session 2, Station Map | historical | yes | after develop contains it | Contained |
| `claude/tender-lovelace-jo518r` | bc7aba7 | none | 61/51 | bc7aba7 | 0 | – | Session 3, Home Station | historical | yes | after develop contains it | Contained |
| `claude/trusting-dirac-jdzh3t` | d8a325e | none | 61/50 | d8a325e | 0 | – | Session 4, memory | historical | yes | after develop contains it | Contained |
| `claude/friendly-edison-wx0i1p` | (Phase 16 head) | none | – | – | shares integration's commits | – | this Phase 16 session's platform branch | keep until the Phase 16 PR merges | later | after merge | Mirrors `integration/phase-16` |
| `main` | 5be7a85 | none | – | 5be7a85 | 0 | – | stable baseline (Phase 12.1) | **permanent** | no | no | New in Phase 16 |
| `develop` | 5be7a85 → Phase 16 merge | none | – | – | 0 | – | integrated development | **permanent** | no | no | New in Phase 16 |
| `integration/phase-16` | Phase 16 head | none | – | – | 6+ (Phase 16 work) | PR to `develop` | Phase 16 | delete after merge | – | after merge | Temporary |

## 3. Other findings

| Check | Result |
|---|---|
| Branch-specific CI assumptions | Only one workflow. Sessions 2, 3 and 4 did not touch CI. Their suites (`tests/station_map`, `tests/home_station`, `tests/memory`) were not run by CI before Phase 16 (added in Phase 16I) |
| Generated files committed | Screenshot galleries (`docs/development/ui-previews/**`), `gallery.pdf` 3.3 MB and `gallery.html` 4.6 MB (Session 2, base64-embedded images), a 2.4 MB demo MBTiles (Natural Earth, public domain, required by the map's offline demo). Intentional. No build outputs, no `.bin`/`.elf`, no databases, no IQ captures |
| Pack size | 44.5 MiB |
| Sensitive data | Pattern scan for Telegram bot tokens, GitHub tokens, AWS keys and private keys across all four tips: matches only in tests (`tests/sdr/test_diag_export.py`, `tests/home_station/test_hs_*.py`). All of them are synthetic tokens with bot id `123456789`, used to test redaction. No real credential found. Values not reproduced here |
| `.gitignore` | covered build dirs, venvs and synthetic IQ. Missing: `.env`, `*.token`, `*.db`, `*.sqlite*`, data dirs, logs (added in Phase 16J) |

## 4. Cleanup plan

See [docs/phase16/REPOSITORY_CLEANUP.md](../../phase16/REPOSITORY_CLEANUP.md). Nothing is deleted without separate
owner approval.
