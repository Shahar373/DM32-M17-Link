<!-- SPDX-License-Identifier: MIT -->
# M17Link Studio on Windows

## התקנה (למשתמש)

אין צורך להתקין Python או Node. נדרשים Windows 10 או 11 (64 סיביות) ו-Microsoft Edge.

1. ב-GitHub: לשונית **Actions**, הרצה ירוקה של **fp31-s2-studio** על הענף, ובתחתית הדף הקובץ
   `M17LinkStudio-windows-unsigned` (נדרשת כניסה ל-GitHub; נשמר 14 יום).
2. חלץ את ה-ZIP והפעל את `M17LinkStudio-Setup.exe`. ההתקנה היא למשתמש הנוכחי בלבד, בלי הרשאות מנהל.
3. הקובץ אינו חתום דיגיטלית, ולכן Windows SmartScreen יזהיר: "מידע נוסף" ואז "הפעל בכל זאת".
4. פתח את **M17Link Studio** מתפריט התחל. לתרגול בלי מכשיר: **M17Link Studio (הדגמה)**.

בלי התקנה: `M17LinkStudio-portable.zip`, לחלץ ולהפעיל את `M17LinkStudio.exe`.

הנתונים נשמרים ב-`%LOCALAPPDATA%\M17Link\Studio` (בהדגמה: `StudioDemo`) ואינם נמחקים בהסרה. אין צורך באינטרנט.

## Technology

The window is the same React screens as the Web CPS, served by a local service on `127.0.0.1` with a random token.
It opens in Microsoft Edge (or Chrome) app mode with its own profile; a Qt WebEngine window is used instead if PySide6
is present; otherwise the default browser.

`docs/fp31/ARCHITECTURE.md` recommends a PySide6 QtWebEngine shell **after a Windows spike**. That spike was not run
(no Windows computer in this session), so Qt is not in the package. The Qt path exists in the code and is untested.
Adding it needs the spike: offline Hebrew RTL, file download, package size.

## Build

```bash
pip install -r tools/windows/studio/requirements.txt
```

```bash
python tools/windows/studio/build.py
```

The installer needs Inno Setup 6: `ISCC.exe windows\studio\M17LinkStudio.iss`. `windows\STUDIO_FP31.bat` runs from a
checkout for developers. The old Studio (`windows\STUDIO.bat`) is unchanged.

## Checksums

The artifact holds `SHA256SUMS` for the installer and the portable zip (`sha256sum -c` format). Nothing is signed: a
sum shows the file is what the build made, not who made it, and there is no SmartScreen reputation.

```powershell
Get-FileHash .\M17LinkStudio-Setup.exe -Algorithm SHA256
```

## What was tested, and how

| Item | Automated (CI, windows-2022) | Interactive Windows UI |
|---|---|---|
| portable program and installed program start and serve the screens (`--check`) | yes | **not done** |
| install and upgrade on a path with spaces and Hebrew; no old library left | yes | not done |
| setup refused while the program runs; uninstall; data kept | yes | not done |
| one instance, new token per run, loopback only, clean exit | `test_process.py` (Linux and Windows) | not done |
| offline: the pages ask nothing outside this computer | `owner_demo.mjs` (Linux, Chromium) | not done |
| Edge or Chrome app window, and fallback to the default browser | fallback function only | **not done** |
| Hebrew at 100, 125, 150 % | browser emulation on Linux | **not done** |
| SmartScreen, desktop icon, Start menu entries | no | not done |

A program that is killed leaves no service (it is a thread of the same process). The Edge window it opened stays, as
an ordinary browser window showing that the service is gone. Demonstration mode shows a banner on every page and uses
its own data folder; real mode reports every device operation as unavailable.

## Owner demonstration

```bash
node tools/apps/owner_demo.mjs
```

Screenshots in [screenshots/owner/](screenshots/owner/): SHAHAR-1 and SHAHARG1 with a SYNTHETIC configuration. The
gateway address `oldsdr` is only typed, never contacted. No telemetry is shown: Studio displays none.
