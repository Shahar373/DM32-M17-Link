"""S2's text and position formats against messages written for this review (never seen by its author) and against hostile input.
usage: LRD_S2=... python scripts/exp_payload.py -> results/payload.json"""
import json, os, pathlib, random, sys
S2 = pathlib.Path(os.environ["LRD_S2"]); sys.path.insert(0, str(S2/"src"))
import numpy as np
from lrd import packet as K, text as T
OUT = pathlib.Path(__file__).resolve().parent.parent/"results"/"payload.json"
M = {
"everyday": ["היי, אנחנו יוצאים עכשיו מהבית ונגיע אליכם בערך בעוד שעה וחצי. תכינו קפה ותגידו לילדים שהסבתא באה איתנו.", "שכחתי את המפתחות של המחסן אצל אבא, אפשר לעבור לקחת אותם בדרך? אני תקוע בעבודה עד מאוחר ולא אספיק היום", "בסוף החלטנו לא לנסוע לצפון בגלל הגשם. ניפגש בשבת אצל רונית בגינה, כל אחד מביא משהו קטן לשולחן, בסדר?"],
"field": ["כוח ב' הגיע לנקודת הכינוס, חסר רכב אחד. ממתינים להוראות ליד מגדל המים הישן. סוללות בקשר בערך חצי, אין פצועים", "איתרנו את המטיילים בנחל, שניים מיובשים קלות ואחת עם נקע בקרסול. צריך ג'יפ עד הסכר ומים, מתחיל להחשיך כאן", "השביל חסום במפולת סלעים אחרי העיקול השלישי. חוזרים ועוקפים דרך המטע, איחור צפוי של ארבעים דקות לפחות"],
"rare words and names": ["ז'קלין וצ'רלי מגיעים מקיבוץ גֶּזֶר דרך צומת פלוגות עם אקסטרקטור הידראולי, קרוואן נגרר ושני חמצנים לקז'ואליטי", "דחוף: אנפילקסיס אצל פרופ' שוורצשילד-קצנלבוגן, ניתן אפינפרין במזרק אוטומטי, מבקשים נט\"ן למצפה גבולות מיידית", "הג'נרטור התחרפן, האלטרנטור מצ'וקמק והקרבורטור מטפטף. צ'יק-צ'ק תזמינו פלאגים NGK וחגורת טיימינג לטרקטורון"],
"numbers and coordinates": ["נ.צ. 32.08537, 34.78182 גובה 47 מ', אזימוט 215, מרחק 1,350 מ'. תדר גיבוי 446.00625, ערוץ 8, טון 103.5, שעה 16:47", "טלפונים: דנה 054-7731902, מוקד 1201, רכב 83-215-67, קוד שער 4471#. הגעה 07:35, יציאה 18:20, חדר 312 קומה 3", "WGS84 31°46'41.2\"N 35°14'08.9\"E, UTM 36R 712845 3517502, alt 762 m, QNH 1013, wind 270/18 kt, temp 11.5 C, 14:05Z"],
"mixed": ["ה-DM32 שלי עושה reboot כל פעם שאני לוחץ PTT ב-high power, ניסיתי firmware 3.1 ו-3.0. יש לך CPS file נקי לשלוח?", "Meet at Nahal Oren parking, ואז עולים ברגל. Bring headlamps, אוהל אחד, stove קטן ו-2 liters water לכל אחד ok?", "תפתח WhatsApp Web, תיכנס ל-Settings > Linked Devices ותעשה scan ל-QR. אם יש Error 403 תתקשר ל-support מיד"],
"links and codes": ["https://maps.app.goo.gl/xK9vQ2mT7bLrWc4J8?g_st=ic&entry=tts וגם https://t.me/joinchat/AAAAAEh3Zq8-Lw2Yx קוד 7Gx-Q2p9", "SN: 4F54-270A-BK48-19FD; key=Zq8Lw2YxT5vN0rJ1hD6s; host 192.168.14.203:8080/api/v2/pos?id=77&fmt=json; user=ops_3!"],
"lines": ["רשימה:\n1) מים 12 ליטר\n2) בטריות AA x24\n3) גז קטן\n4) חבל 30 מ'\n5) מפה 1:50,000\n6) תחבושות\n7) פנסים x4\nתודה, יואב"],
"English": ["Generator 2 tripped at 0340, restarted OK. Fuel at 35 percent, resupply needed by noon. Two crew on shift, all fine.", "Path washed out past the second ford; turning back to the ridge hut. ETA 1910. Please tell Miriam not to wait dinner."],
}
def trim(s, n=100):
    while T.visible(s) > n: s = s[:-1]
    return s
rows = []; r = random.Random(4)
for g, ms in M.items():
    for s in ms:
        s = trim(s); b = T.encode(s, T.Model.load("2s")); ok = T.decode(b+[0]*40, T.Model.load("2s")) == s
        q = K.pack_text(s, 3); back = None if q is None else K.unpack_text(q)["text"] == s
        rows.append(dict(group=g, visible=T.visible(s), utf8_bits=8*len(s.encode()), pages5=T.fixed_pages(s), small_model=len(T.encode(s, T.Model.load("1"))), chosen_model=len(b), burst_bits=None if q is None else q.size+K.CRC, round_trip=ok and back is not False))
def rnd(pool): return "".join(r.choice(pool) for _ in range(100))
pools = {"random Hebrew letters": T.HEB, "random Latin, digits, marks": "".join(c for c in T.SYMS[2:] if c not in T.HEB), "Arabic": "ابتثجحخدذرزسشصضطظعغفقكلمنهوي ", "Cyrillic": "абвгдежзийклмнопрстуфхцчшщ ", "emoji": "😀🚑🔥🏕🆘🧭", "niqqud (base+mark)": None}
fuzz = []
for g, p in pools.items():
    z = []; bad = 0
    for _ in range(40):
        s = rnd(p) if p else "".join(r.choice(T.HEB)+r.choice("\u05b0\u05b4\u05b7\u05b8\u05bc") for _ in range(100))
        try:
            q = K.pack_text(s); z.append(len(T.encode(s, T.Model.load("2s"))))
            if q is None: bad += 1
            else: assert K.unpack_text(q)["text"] == s
        except AssertionError: bad += 1000
    fuzz.append(dict(input=g, mean_bits=float(np.mean(z)), max_bits=int(max(z)), refused_share=bad/40))
# any Unicode: round trip without size limit
bad = 0
for _ in range(3000):
    s = "".join(chr(r.choice([r.randrange(32, 0x250), r.randrange(0x590, 0x700), r.randrange(0x2000, 0x2200), r.randrange(0x1F300, 0x1FAFF), 10, 13, 9, 0])) for _ in range(r.randrange(0, 40)))
    bad += T.decode(T.encode(s, T.Model.load("2s"))+[0]*40, T.Model.load("2s")) != s
# zero padding ambiguity: does a coded text followed by zeros ever decode longer or shorter?
# position
pos = []; lat = np.random.default_rng(1)
def dist(a, b, c, d):
    la, lb = np.radians(a), np.radians(c); dl = np.radians((d-b+180) % 360-180)
    return 6371000*2*np.arcsin(np.sqrt(np.sin((lb-la)/2)**2+np.cos(la)*np.cos(lb)*np.sin(dl/2)**2))
P = [(x, y) for x in (-90, -89.99999, 0, 31.7683, 89.99999, 90) for y in (-180, -179.9999999, 0, 35.2137, 179.9999999, 180)]+[(float(a), float(b)) for a, b in zip(lat.uniform(-90, 90, 5000), lat.uniform(-180, 180, 5000))]
e = []
for a, b in P:
    u = K.unpack_position(K.pack_position(K.Position(a, b, 100, 50, 3))); e.append(float(dist(a, b, u["lat"], u["lon"])))
alt = {h: K.unpack_position(K.pack_position(K.Position(0, 0, h)))["alt_m"] for h in (-600, -430, 0, 4, 5, 2224, 4600, 5000, 8849)}
edge = {}
for n, p in {"no fix": K.Position(None, None, kind=K.NOFIX), "NaN": K.Position(float("nan"), 1.), "lat 91": K.Position(91., 0.), "none as GPS": K.Position(None, None), "future age": K.Position(1., 1., age_s=-5), "age 86400": K.Position(1., 1., age_s=86400), "battery 101": K.Position(1., 1., battery=101)}.items():
    try: edge[n] = str(K.unpack_position(K.pack_position(p)))
    except Exception as x: edge[n] = "refused: "+repr(x)
res = dict(messages=rows, fuzz=fuzz, unicode_round_trip_failures=f"{bad} of 3000", position=dict(max_error_m=max(e), median_error_m=float(np.median(e)), altitude=alt, edge=edge, battery={b: K.unpack_position(K.pack_position(K.Position(0, 0, battery=b)))["battery"] for b in (0, 8, 9, 10, 15, 20, 50, 100)}))
OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1))
for x in rows: print(*x.values(), sep=" | ")
for x in fuzz: print(x)
print(res["unicode_round_trip_failures"], json.dumps(res["position"], indent=0)[:1500])
c = np.array([x["chosen_model"]+33 for x in rows]); print("fits 448:", (c <= 448).mean(), "fits 576:", (c <= 576).mean(), "of", len(c), "max", c.max())
