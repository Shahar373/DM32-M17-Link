# Phase 17A: master checklist

Persistent checklist for the session. `[x]` done with evidence; `[~]` done partially (reason given); `[ ]` not done.

## Session start

# Session 17A: AES-256-CTR preliminary research
- Branch: docs/phase17a-security-research (from develop @ 4f939874e3fcdf3ae1a37231f41ad0f80cb16ef2, the expected baseline 4f93987)
- Goal: feasibility research for AES-256-CTR confidentiality of text and location content; no implementation
- Owns (may edit): docs/phase17a/, research/phase17a/
- Reads only: everything else, and RadioFoundry at the pinned SHA (scratch clone outside the repository)
- Shared contracts used: none changed
- Will NOT do: flash, transmit, open SDRs, real Telegram, change the RadioFoundry pin, force-push, generate keys
- Expected hot-file edits: none

## Git workflow
- [x] Fetched `develop`; verified HEAD = `4f93987` (full SHA above)
- [x] Created `docs/phase17a-security-research`; no push to `develop` or `main`; no force-push
- [x] Commits in logical batches, pushed as checkpoints
- [x] PR to `develop` opened and left open (see HANDOFF)

## Repository review (§5)
- [x] AGENTS.md, STATUS.md, ROADMAP.md, PHASE17_SECURITY_DESIGN.md, docs/phase16, docs/memory, docs/phase12, docs/station-map, docs/home-station, docs/development (relevant parts)
- [x] Firmware TX rules, TNC, core RX, SDR decoder, SDK bearer, CPS model (read-only)
- [x] RadioFoundry hardware, modem, DebugLink, DMR AES, settings, memory windows, features.mk
- [x] Findings: REPOSITORY_AUDIT.md

## Modules
- [x] A AES-256-CTR (technical + Hebrew): AES256_CTR_RESEARCH.md
- [x] B Hardware with confidence labels and unknowns: HARDWARE_CAPABILITIES.md
- [x] C Memory budget (verified against Phase 16 reports): MEMORY_FEASIBILITY.md
- [x] D Library evaluation, ranked: LIBRARY_COMPARISON.md
- [x] E Isolated benchmarks: research/phase17a/bench, BENCHMARK_METHODOLOGY.md, BENCHMARK_RESULTS.md
  - [x] KATs (FIPS 197 C.3, SP 800-38A F.5.5/F.5.6), 10 variants pass
  - [x] Cross-check vs pyca, 200 synthetic cases + carry case
  - [x] Host timing, 2 runs × 31 samples
  - [x] ck803s sizes and static stack (BUILD-SIZE EVIDENCE)
  - [~] On-target cycles and stack high-water: not possible without the radio or a C-SKY emulator
- [x] F Security limitations: SECURITY_LIMITATIONS.md
- [x] G Key management: KEY_MANAGEMENT_REVIEW.md
- [x] H Application boundaries with diagram: APPLICATION_BOUNDARIES.md
- [x] I UX concepts, EN + HE, offline gallery: UX_CONCEPTS.md, ui-concepts/index.html
- [x] J M17 standard review (v2.2.0): M17_STANDARD_REVIEW.md
- [~] K Regulatory review (Israel): REGULATORY_REVIEW.md. Some gov.il pages refused automated access; the amateur licence annex was not obtained
- [x] L Feasibility conclusion (15 questions): FEASIBILITY_CONCLUSION.md

## Deliverables (§18)
- [x] All 23 Markdown files in docs/phase17a/
- [x] RESEARCH_DASHBOARD.html (offline; charts, tables, badges; 0 console errors in Chromium)
- [x] REPORT_HE.md with the 29 sections and "הסבר פשוט"

## Boundaries kept
- [x] No production file modified (only docs/phase17a/, research/phase17a/)
- [x] No radio, SDR, Pi or Telegram contact; no flashing; no transmission
- [x] No production key; only published test keys and synthetic patterns
- [x] No packet layout or encrypted radio packet generator produced
- [x] Toolchain fetched into a scratch directory, not firmware/_work; RadioFoundry pin unchanged
