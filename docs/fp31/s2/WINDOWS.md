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
