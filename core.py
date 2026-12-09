"""Örnek işyeri takvimi, izin ve puantaj kuralları."""

from datetime import date, timedelta
import json
import sqlite3
from contextlib import closing
from uuid import uuid4

COMPANIES = ["Çağdaş Makina", "Coiltech Makina", "Coiltech Teknoloji"]
DEPTS = ["Kaynak", "Montaj", "Tasarım", "Teknik Servis", "Planlama", "Muhasebe"]
TYPES = ["Yıllık izin", "İdari izin", "Ücretsiz izin", "Rapor", "Dış görev"]
NOW = date(2026, 12, 9)
HOL = {}


def days(a, b):
    while a <= b:
        yield a
        a += timedelta(days=1)


for year, ram, kur in [(2026, (3, 20), (5, 27)), (2027, (3, 9), (5, 16))]:
    for m, d in [(1, 1), (4, 23), (5, 1), (5, 19), (7, 15), (8, 30), (10, 29)]:
        HOL[date(year, m, d)] = 1
    HOL[date(year, 10, 28)] = 0.5
    for md, length in [(ram, 3), (kur, 4)]:
        start = date(year, *md)
        HOL[start - timedelta(days=1)] = 0.5
        for i in range(length):
            HOL[start + timedelta(days=i)] = 1


def uid():
    return uuid4().hex[:12]


def schedule(d):
    if d.weekday() >= 5 or HOL.get(d) == 1:
        return 0
    return 0.5 if HOL.get(d) == 0.5 else 1


def day_units(a, b, part):
    if b < a or a.year < 2026 or b.year > 2027 or (part != "Tam gün" and a != b):
        raise ValueError(
            "2026–2027 içinde geçerli bir tarih aralığı seçin. Yarım gün için tek tarih gerekir."
        )
    result = {}
    for d in days(a, b):
        u = schedule(d)
        if part == "Öğleden sonra" and HOL.get(d) == 0.5:
            u = 0
        if u:
            result[str(d)] = min(u, 1 if part == "Tam gün" else 0.5)
    return result


def overlap(x, y):
    return bool(
        set(x["actual"] if x.get("status") == "Kullanıldı" else x["plan"])
        & set(y["plan"])
    ) and (x["part"] == y["part"] or "Tam gün" in (x["part"], y["part"]))


def balance(s, e):
    used = sum(
        sum(l["actual"].values())
        for l in s["leave"].values()
        if l["emp"] == e and l["kind"] == TYPES[0] and l["status"] == "Kullanıldı"
    )
    return (
        s["person"][e]["opening"]
        + sum(v["units"] for v in s["accrual"].values() if v["emp"] == e)
        - used
    )


def reserved(s, e):
    return sum(
        sum(l["plan"].values())
        for l in s["leave"].values()
        if l["emp"] == e and l["kind"] == TYPES[0] and l["status"] == "Onaylandı"
    )


GROUPS = "person leave raw correction meal orders cases stock issues close calendar accrual".split()


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def init(path):
    with closing(connect(path)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS journal (seq INTEGER PRIMARY KEY, ts TEXT DEFAULT CURRENT_TIMESTAMP, actor TEXT, action TEXT, grp TEXT, item TEXT, payload TEXT)"
        )
        for op in ("UPDATE", "DELETE"):
            db.execute(
                f"CREATE TRIGGER IF NOT EXISTS lock_{op} BEFORE {op} ON journal BEGIN SELECT RAISE(ABORT,'Eklemeli işlem geçmişi'); END"
            )
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM journal LIMIT 1").fetchone():
            return
        first = "Deniz Ece Arda Selin Mert Ekin Ceren Barış Aslı Efe İpek Burak Duru Ozan İrem Umut Ada Fırat Defne Tolga".split()
        last = "Aksu Ergin Ilgın Sönmez Karaca Duman Alkan Günay Yalın Sezer".split()
        rows = []

        def add(g, k, v):
            rows.append(
                ("Örnek veri", "Açılış", g, k, json.dumps(v, ensure_ascii=False))
            )

        for i in range(159):
            e = f"P{i + 1:03}"
            company = COMPANIES[0 if i < 100 else 1 if i < 150 else 2]
            dept = DEPTS[i % 6]
            add(
                "person",
                e,
                dict(
                    name=f"{first[i % 20]} {last[i // 20]}",
                    company=company,
                    dept=dept,
                    opening=-17 if i == 4 else 20,
                    active=True,
                    group="Teknik servis"
                    if dept == "Teknik Servis"
                    else "Üretim"
                    if dept in DEPTS[:2]
                    else "Ofis",
                ),
            )
            for d in days(date(2026, 11, 1), date(2026, 12, 9)):
                if (
                    not schedule(d)
                    or (i == 1 and d == date(2026, 12, 4))
                    or (i == 3 and d == date(2026, 12, 8))
                ):
                    continue
                intervals = [["07:30", "17:30"]]
                if i == 0 and d == date(2026, 12, 8):
                    intervals = [["07:30", ""]]
                if i == 2 and d.day == 8:
                    intervals = [["07:30", "10:00"], ["14:00", "17:30"]]
                if i % 8 == 0 and d.day == 7:
                    intervals = [["07:30", "20:30"]]
                if d == NOW:
                    intervals = [["07:30", ""]]
                add(
                    "raw",
                    f"{e}/{d}",
                    dict(pairs=intervals, source="Demo terminali T01"),
                )
        for key, e, kind, d in [
            ("20261204-073000-P002", "P002", TYPES[0], "2026-12-04"),
            ("20261208-073000-P004", "P004", "Dış görev", "2026-12-08"),
        ]:
            add(
                "leave",
                key,
                dict(
                    emp=e,
                    kind=kind,
                    start=d,
                    end=d,
                    part="Tam gün",
                    plan={d: 1},
                    actual={d: 1},
                    status="Kullanıldı",
                    reason="Örnek kayıt",
                    road=False,
                    request_signed=True,
                    use_signed=True,
                    advance=False,
                ),
            )
        for article, size, n in [
            ("Ayakkabı", "42", 12),
            ("Yelek", "L", 18),
            ("Hırka", "M", 10),
        ]:
            add("stock", article + " / " + size, dict(qty=n, minimum=3))
        db.executemany(
            "INSERT INTO journal(actor,action,grp,item,payload) VALUES(?,?,?,?,?)", rows
        )


def read(path):
    with closing(connect(path)) as db:
        rows = db.execute("SELECT * FROM journal ORDER BY seq").fetchall()
    s = {g: {} for g in GROUPS}
    for r in rows:
        s[r["grp"]][r["item"]] = json.loads(r["payload"])
    return s, rows[-1]["seq"] if rows else 0


def commit(path, rev, actor, action, changes):
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT MAX(seq) FROM journal").fetchone()[0] != rev:
            raise ValueError(
                "Başka bir işlem kaydedildi. Sayfayı yenileyip tekrar kontrol edin."
            )
        for group, key, val in changes:
            db.execute(
                "INSERT INTO journal(actor,action,grp,item,payload) VALUES(?,?,?,?,?)",
                (actor, action, group, key, json.dumps(val, ensure_ascii=False)),
            )


def check_open(s, company, dates):
    if any(
        s["close"].get(f"{company}/{str(d)[:7]}", {}).get("locked", False)
        for d in dates
    ):
        raise ValueError("Bu şirket için dönem kapalı.")


def minute(t):
    h, m = map(int, t.split(":"))
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError("Saat 00:00–23:59 aralığında olmalı.")
    return 60 * h + m


def hours(pairs):
    # Tek vardiya günü; mola yalnız kart aralığı ile kesiştiği kadar düşer.
    spans = []
    total = 0
    for a, b in pairs:
        if not b:
            return None
        x, y = minute(a), minute(b)
        if y == x:
            raise ValueError("Giriş ve çıkış aynı olamaz.")
        if y < x:
            y += 1440
        if y - x > 16 * 60:
            raise ValueError("16 saati aşan vardiyayı inceleyin.")
        if any(x < v and u < y for u, v in spans):
            raise ValueError("Çakışan kart aralıkları.")
        spans.append((x, y))
        total += y - x - max(0, min(y, 780) - max(x, 720))
    return round(total / 60, 2)


def index_data(s):
    leave = {}
    corr = {}
    plans = {}
    for l in s["leave"].values():
        if l["status"] in ("Talep", "Onaylandı", "Kullanıldı"):
            dates = l["actual"] if l["status"] == "Kullanıldı" else l["plan"]
            for day in dates:
                plans.setdefault(f"{l['emp']}/{day}", []).append(
                    (
                        l["kind"],
                        "Onaylandı" if l["status"] == "Kullanıldı" else l["status"],
                    )
                )
        if l["status"] in ("Onaylandı", "Kullanıldı"):
            for d, u in (
                l["actual"] if l["status"] == "Kullanıldı" else l["plan"]
            ).items():
                leave.setdefault(f"{l['emp']}/{d}", []).append(
                    (l["kind"], u, l["status"])
                )
    for c in s["correction"].values():
        if c["status"] == "Onaylandı":
            corr[c["key"]] = c
    return leave, corr, plans


def daily(s, index, e, d, clock):
    key = f"{e}/{d}"
    person = s["person"][e]
    leaves = index[0].get(key, [])
    corr = index[1].get(key, {})
    raw = s["raw"].get(key, {})
    pairs = corr.get("pairs", raw.get("pairs", []))
    h = hours(pairs) if pairs else 0
    target = 4.5 if HOL.get(d) == 0.5 and schedule(d) else schedule(d) * 9
    # Örnek vardiyada tatil öncesi çalışılabilir saat 07.30–12.00.
    excused = sum(u for k, u, status in leaves if k != "Dış görev") * 9
    field = corr.get("field", 0)
    status = "Tamam"
    missing = ot = double = 0
    if str(d) < person.get("start_date", "") or str(d) > person.get("end_date", "9999"):
        status = "Kadro dışı"
    elif d > clock:
        status = (
            " · ".join(f"{phase} / {kind}" for kind, phase in index[2].get(key, []))
            or "Gelecek"
        )
    elif d == clock:
        status = "Açık vardiya"
    elif h is None:
        status = "Eksik kart"
    elif any(k == "Dış görev" for k, u, t in leaves) and not field:
        status = "Görev saati bekliyor"
    elif any(k != "Dış görev" and u == 1 for k, u, t in leaves) and (h or field):
        status = "İzin / kart çakışması"
    elif not pairs and not leaves and not corr and target:
        status = "Açıklama bekliyor"
    else:
        worked = h + field
        missing = max(0, target - excused - worked)
        extra = max(0, worked - target)
        if d.weekday() == 6 or HOL.get(d) == 1:
            double = extra
        elif HOL.get(d) == 0.5:
            # Bayram başlangıcı 13.00. Kart aralıklarının tatil bölümünü ayır.
            for a, b in pairs:
                x, y = minute(a), minute(b)
                if y < x:
                    y += 1440
                double += max(0, y - max(x, 780)) / 60
            ot = max(0, worked - double - target)
        else:
            ot = extra
        status = ", ".join(k for k, u, t in leaves) or (
            "Eksik süre" if missing else "Tamam" if worked else "Tatil"
        )
    return {
        "Şirket": person["company"],
        "Sicil": e,
        "Ad soyad": person["name"],
        "Departman": person["dept"],
        "Grup": person["group"],
        "Tarih": str(d),
        "Durum": status,
        "Giriş / çıkış": " · ".join(a + "–" + (b or "…") for a, b in pairs),
        "Kart saati": h,
        "Dış görev saati": field,
        "Eksik saat": round(missing, 2),
        "%50 adayı": round(ot, 2),
        "%100 adayı": round(double, 2),
        "Kaynak": "Onaylı düzeltme" if corr else raw.get("source", ""),
    }


def tr_key(text):
    import unicodedata

    alphabet = " abcçdefgğhıijklmnoöprsştuüvyz"
    value = (
        unicodedata.normalize("NFC", text)
        .translate(str.maketrans({"I": "ı", "İ": "i"}))
        .lower()
    )
    return tuple(
        alphabet.index(ch) if ch in alphabet else 100 + ord(ch) for ch in value
    )


def document_number(state, employee, timestamp):
    base = f"{timestamp:%Y%m%d-%H%M%S}-{employee}"
    candidate = base
    i = 1
    while any(
        candidate in state[g] for g in ("leave", "correction", "issues", "cases")
    ):
        i += 1
        candidate = f"{base}-{i:02d}"
    return candidate


def balance_fields(before, units, kind):
    debit = sum(units.values()) if kind == TYPES[0] else 0
    return dict(before=before, debit=debit, after=before - debit)
