# Phase 17A: preliminary regulatory review (Israel)

**This is preliminary research, not a legal opinion.** Sources were read on 2026-12-15 through web fetches; some
official pages (gov.il service pages) refused automated access (HTTP 403) and could not be read. Every finding is
labelled **DOCUMENTED** (text read in the source) or **INTERPRETATION**. Nothing here authorises any transmission.
Owning a radio or an amateur licence is not evidence that encrypted operation is permitted.

## 1. International: ITU Radio Regulations

- **DOCUMENTED.** RR No. 25.2A (WRC-03): "Transmissions between amateur stations of different countries shall not be
  encoded for the purpose of obscuring their meaning, except for control signals exchanged between earth command
  stations and space stations in the amateur-satellite service." Source: ITU-R WP5A, "ITU-R texts relating to the
  amateur and amateur-satellite services", 5A/TEMP/141, updated 21 May 2026,
  https://www.itu.int/dms_pub/itu-r/oth/0a/06/R0A060000670001MSWE.docx
- **INTERPRETATION.** The ITU text literally addresses international amateur traffic; national rules decide domestic
  traffic. Most administrations, including Israel per §2, extend the plain-language requirement to all amateur
  traffic.

## 2. Amateur radio in Israel

- **DOCUMENTED.** Ministry of Communications, Spectrum Engineering, sample examination questions for the grade C
  (ג') amateur certificate (undated PDF):
  https://www.gov.il/BlobFolder/service/radio-amateurs-certificates/he/RadioAmateur_Sample%20questions%20in%20the%20examination%20of%20the%20Ministry%20of%20Communications%20for%20a%20third-degree%20radio%20amateur.pdf
  Question "מהו אופן ותוכן השידור המותר לחובב רדיו?" with options including "תקשורת בשפה גלויה בעניינים פרטיים"
  and "תקשורת מוצפנת, שאינה בשפה גלויה". The PDF has no answer key; the intended answer is evidently plain
  language. The exam refers to "נספח ג' שברישיון הפעלת תחנת אלחוט חובב רדיו" (annex C of the station licence).
- **DOCUMENTED.** Wireless Telegraphy Regulations (Licences, Certificates and Fees), 1987 (תקנות הטלגרף האלחוטי
  (רשיונות, תעודות ואגרות), תשמ"ז-1987): reg. 10 defines amateur use as hobby or technical research without
  financial interest; reg. 11(ג) requires operation "בתנאים שפורטו בתעודה"; reg. 15 requires a declaration of
  communications secrecy. No explicit cipher clause was found in the copy read (Hebrew Wikisource, edited 2 Feb 2026,
  https://he.wikisource.org/wiki/תקנות_הטלגרף_האלחוטי_(רשיונות,_תעודות_ואגרות); Nevo copy not fetched).
- **DOCUMENTED.** Wireless Telegraphy Ordinance [New Version], 1972: no cipher provision found
  (https://he.wikisource.org/wiki/פקודת_הטלגרף_האלחוטי, edited 29 Oct 2026).
- **INTERPRETATION (medium-high confidence).** Encrypted content on Israeli amateur frequencies is not permitted:
  the binding rule appears to sit in the licence conditions (annex C), which could not be obtained, backed by the
  Ministry's own examination material and RR 25.2A. **Encryption of text or location content on amateur bands
  should be treated as prohibited unless the Ministry states otherwise in writing.** This matches the existing
  project position (ROADMAP Phase 17, PHASE17_SECURITY_DESIGN §1, FUTURE_CAPABILITIES §1).

## 3. Other authorisation categories

| Category | Finding | Label |
|---|---|---|
| Licensed private land-mobile radio (קשר אלחוטי פרטי) | Licensed under the 1987 regulations via a licensed dealer (gov.il service page, 403 to the fetcher; search snippets only). **No public rule found either allowing or forbidding encryption.** Conditions would be in the individual licence; equipment needs conformity approval | DOCUMENTED (existence) / UNKNOWN (encryption) |
| Commercial radio operation | Same licensing framework; frequencies and conditions per licence. Not researched further | UNKNOWN |
| Licence-exempt PMR446 | Wireless Telegraphy Regulations (Conformity Approvals), 2021, First Schedule item 43: 446-446.2 MHz, 500 mW e.r.p., 16 channels, ETSI EN 303 405 or EN 300 296, ≤ 12.5 kHz, use "מכשיר קשר דיבור חד-מגמי (Simplex)"; reg. 2(א) exempts conforming devices from licensing (https://www.nevo.co.il/law_html/law01/502_483.htm; published 29 Mar 2021, last amendment 5 Mar 2023). Nothing on encryption. **The DM-32UV is not a PMR446 type-conforming device** (power up to 8 W, no fixed antenna); the exemption does not cover it (INTERPRETATION) | DOCUMENTED / INTERPRETATION |
| Laboratory software simulation | No radio emission; the spectrum rules do not apply to software that does not transmit (INTERPRETATION). Phase 17A stayed here | INTERPRETATION |
| Offline cryptographic research | Since 21 Mar 2026 see §4; no radio aspect | INTERPRETATION |
| Transmission into a dummy load / shielded test | Still an emission from a licensed-category transmitter; not researched. Needs confirmation before any bench test of protected content | UNKNOWN |

## 4. Encryption control (not a spectrum rule)

- **DOCUMENTED (secondary sources).** The Control of Commodities and Services (Engagement in Encryption Items) Order,
  1974 was revoked by an order signed by the Minister of Defence on 18 Nov 2025, effective four months after
  publication (21 Mar 2026). Domestic "engagement" licences lapsed; export control moves to DECA (military end use)
  and the Ministry of Economy (dual-use, Wassenaar Category 5 Part 2). Sources: Shibolet, 26 Nov 2025,
  https://www.shibolet.com/en/revocation-of-the-encryption-order/ ; Pearl Cohen, 27 Nov 2025,
  https://www.pearlcohen.com/israel-begins-transition-to-a-new-regime-regulating-encryption/ . The official Reshumot
  text was not fetched; a Ministry of Economy draft (10 Nov 2025) on removing information security from the dual-use
  order has unknown final status.
- **INTERPRETATION.** Developing and using AES software domestically appears not to need a defence licence after
  21 Mar 2026. Publishing or exporting firmware with encryption could still fall under export rules; open-source and
  publicly available software is typically treated differently under Wassenaar's notes, but how Israel applies them
  was not confirmed.

## 5. Questions that need an authority or a professional

| ID | Question | To |
|---|---|---|
| Q-REG-1 | The exact text of the amateur station licence conditions (annex C): plain language required? Any exception (e.g. for domestic traffic, emergency drills, experimental licences)? | Ministry of Communications, amateur desk |
| Q-REG-2 | Is encrypted text/data permitted under a private land-mobile licence, on which frequencies, with which equipment approval? | Ministry of Communications, private radio licensing |
| Q-REG-3 | Does item 43 (PMR446) cover digital data or encrypted voice? (relevant only for other equipment) | Ministry of Communications |
| Q-REG-4 | If content is enciphered inside a payload whose standard header says "no encryption", is that treated as encryption (it is) and as concealment? | Ministry of Communications / lawyer |
| Q-REG-5 | Does publishing open-source firmware containing AES need any export licence after 21 Mar 2026? | Ministry of Economy (dual-use), DECA, lawyer |
| Q-REG-6 | Confirm the Reshumot citation of the revocation order and that no domestic-use rule replaced it | Lawyer |
| Q-REG-7 | May a lab test transmit protected content into a dummy load or shielded enclosure, under which licence? | Ministry of Communications |

## 6. Conclusion for the project

- Offline research and host-only simulation (what Phase 17A did) raise no spectrum question.
- **Any over-the-air use of protected content requires a licence category that permits it, confirmed in writing,
  before code is enabled on a radio.** On amateur frequencies the available evidence says no.
- The protocol supporting encryption (M17 AES) is not evidence that its use is permitted; the spec itself says so.
- The existing TX rule (no encryption bits) and "nothing enabled by default" remain in force.
