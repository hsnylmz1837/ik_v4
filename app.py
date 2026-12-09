from pathlib import Path
from tempfile import gettempdir
import os
import base64
from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo
from calendar import monthrange
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from core import (
    COMPANIES,
    DEPTS,
    TYPES,
    NOW,
    HOL,
    days,
    uid,
    schedule,
    day_units,
    overlap,
    balance,
    reserved,
    check_open,
    hours,
    index_data,
    daily,
)
from storage import connect, init, read, commit
from core import tr_key, document_number, balance_fields
from storage import legacy_balances
from reports import fields, pdf, print_html, excel

st.set_page_config(page_title="Personel ve Puantaj", page_icon="📅", layout="wide")
ROOT = Path(__file__).parent
if "sim" not in st.session_state:
    st.session_state.sim = uid()
path = os.environ.get("IK_DEMO_DB") or str(
    Path(gettempdir()) / f"ik-demo-{st.session_state.sim}.sqlite"
)
try:
    secure = st.secrets.get("mode", "demo") == "pilot"
except FileNotFoundError:
    secure = False
ident = {}
if secure:
    if not st.user.is_logged_in:
        st.title("Personel işleri")
        if st.button("Kurumsal hesapla giriş"):
            st.login()
        st.stop()
    subject = st.user.get("sub", "")
    ident = dict(st.secrets.get("users", {}).get(subject, {}))
    if not ident:
        st.error("Bu hesap için şirket ve görev ataması bulunmuyor.")
        if st.button("Çıkış"):
            st.logout()
        st.stop()
    path = st.secrets["database_url"]
    if not str(path).startswith(("postgresql://", "postgres://")):
        st.error("Pilot için kalıcı PostgreSQL bağlantısı gerekiyor.")
        st.stop()


@st.cache_resource
def prepare(p):
    init(p)
    return True


if secure:
    prepare(path)
else:
    init(path)
s, revision = read(path)
people = s["person"]
idx = index_data(s)
roles = [
    "İK",
    "Çalışan",
    "Birim müdürü",
    "Teknik servis müdürü",
    "Muhasebe",
    "İdari işler",
    "Depo",
]
nav = [
    "Genel bakış",
    "Personel listele",
    "İzinler ve belgeler",
    "Kart hareketleri",
    "Aylık puantaj",
    "Mesai yemeği",
    "Giriş ve çıkış",
    "Kıyafet ve zimmet",
    "İşlem geçmişi",
    "Kılavuz",
]
with st.sidebar:
    st.title("Personel işleri")
    st.caption("SENARYO ORTAMI · kurgusal veriler")
    page = st.radio("Çalışma alanı", nav, key="Çalışma alanı")
    role = ident["role"] if secure else st.selectbox("Deneme rolü", roles)
    company = ident["company"] if secure else st.selectbox("İşveren", COMPANIES)
    dept = (
        "Teknik Servis"
        if role == "Teknik servis müdürü"
        else (
            ident["dept"]
            if secure
            else st.selectbox(
                "Birim",
                [d for d in DEPTS if d != "Teknik Servis"],
                filter_mode="contains",
            )
        )
        if role == "Birim müdürü"
        else None
    )
    clock = (
        datetime.now(ZoneInfo("Europe/Istanbul")).date()
        if secure
        else st.date_input(
            "Senaryo tarihi",
            NOW,
            min_value=date(2026, 1, 1),
            max_value=date(2027, 12, 31),
        )
    )
    scope = {
        k: v
        for k, v in people.items()
        if v["company"] == company
        and (not dept or v["dept"] == dept)
        and v.get("start_date", "") <= str(clock)
    }

    scope = dict(sorted(scope.items(), key=lambda kv: (tr_key(kv[1]["name"]), kv[0])))

    def label(e):
        return f"{e} · {people[e]['name']}"

    if role == "Çalışan":
        own = (
            ident["emp"]
            if secure
            else st.selectbox(
                "Çalışan kimliği", scope, format_func=label, filter_mode="contains"
            )
        )
        if own not in scope:
            st.error("Sicil ve şirket eşleşmedi.")
            st.stop()
        scope = {own: people[own]}
    else:
        own = None
    if secure:
        st.caption(role + " · " + company)
        if st.button("Oturumu kapat"):
            st.logout()

actor = (
    (str(st.user.get("sub")) + " / " if secure else "")
    + role
    + " · "
    + (own or company + (" / " + dept if dept else ""))
)
manager = role in ("Birim müdürü", "Teknik servis müdürü")


def save(action, changes):
    commit(path, revision, actor, action, changes)
    st.session_state["notice"] = action + " kaydedildi."
    st.rerun()


def new_id(emp):
    return document_number(s, emp, datetime.now(ZoneInfo("Europe/Istanbul")))


def choose_employee(key="employee", options=None):
    options = list(scope if options is None else options)
    if st.session_state.get(key) not in options:
        st.session_state[key] = options[0]
    return st.selectbox(
        "Personel", options, format_func=label, key=key, filter_mode="contains"
    )


def tone(v):
    text = str(v)
    for words, color in [
        (("Reddedildi", "İptal", "Eksik kart", "İzin / kart", "Açıklama"), "red"),
        (
            (
                "Talep",
                "Bekliyor",
                "Bekleniyor",
                "Açık vardiya",
                "Eksik süre",
                "Görev saati",
            ),
            "orange",
        ),
        (("Onaylandı", "Dış görev"), "blue"),
        (("Kullanıldı", "Tamam", "Teslim"), "green"),
    ]:
        if text.startswith(words):
            return color
    return "gray"


def tint(v):
    background = {
        "red": "#f8d5d2",
        "orange": "#ffe8ad",
        "blue": "#d1e7ff",
        "green": "#c7eed9",
        "gray": "#e8edf0",
    }[tone(v)]
    return f"background-color:{background};color:#16272c"


def badge(v):
    return f":{tone(v)}-background[{v}]"


def table(data):
    if len(data):
        df = pd.DataFrame(data)
        cols = [c for c in ("Durum", "Bildirim", "Teyit", "Açık") if c in df]
        st.dataframe(
            df.style.map(tint, subset=cols) if cols else df,
            hide_index=True,
            width="stretch",
        )
    else:
        st.caption("Bu seçimde kayıt yok.")


def task_rows(rows, section, target):
    if not rows:
        st.caption("Bu seçimde kayıt yok.")
        return
    for row in rows:
        emp = row["Sicil"]
        doc = row.get("Belge")
        day = row.get("Tarih")
        supervisor = (
            "Teknik Servis Müdürü"
            if people[emp]["group"] == "Teknik servis"
            else "Birim Müdürü"
        )
        owner = {"gun": "Çalışan", "onceki": "Çalışan", "asillar": "İK"}.get(
            section, supervisor
        )
        details = [
            emp,
            people[emp]["name"],
            day,
            doc,
            row.get("Açık") or row.get("Durum"),
        ]
        if not doc:
            details.append(people[emp]["dept"])
        if section in ("gun", "onceki") and row.get("Takip") == "Müdür / vekil":
            owner = supervisor
        title = (
            owner + " / " + " - ".join(str(v) for v in details if v and v != "Bekliyor")
        )
        st.button(
            title + " - " + badge("Bekliyor"),
            key=f"task-{section}-{emp}-{day}-{doc}",
            on_click=jump,
            args=(target, emp, doc, day),
            width="stretch",
        )


def header(t, desc):
    st.title(t)
    st.caption(desc)


def month_picker():
    c1, c2 = st.columns(2)
    year = c1.selectbox("Yıl", [2026, 2027], index=clock.year - 2026)
    month = c2.selectbox("Ay", list(range(1, 13)), index=clock.month - 1)
    return date(year, month, 1)


def allow(condition, msg="Bu işlemi seçili rolde yapamazsınız."):
    if not condition:
        raise ValueError(msg)


def timeline_data(start, subset):
    end = start.replace(day=monthrange(start.year, start.month)[1])
    return [daily(s, idx, e, d, clock) for e in subset for d in days(start, end)]


def can_confirm_usage(item):
    employee = scope.get(item["emp"])
    return bool(
        employee
        and manager
        and item["status"] == "Onaylandı"
        and (employee["group"] != "Teknik servis" or role == "Teknik servis müdürü")
    )


def overview():
    st.html("""<style>[class*="st-key-task-"] button {
        justify-content:flex-start; text-align:left;
    } [class*="st-key-task-"] button p {text-align:left}</style>""")
    header("Genel bakış", company + " · " + str(clock))
    records = [daily(s, idx, e, clock - timedelta(days=1), clock) for e in scope]
    prev = str(clock - timedelta(days=1))
    if schedule(clock - timedelta(days=1)) and not any(
        k.endswith("/" + prev) and people[k.split("/")[0]]["company"] == company
        for k in s["raw"]
    ):
        st.warning(
            "Şirket genelinde önceki iş gününün terminal verisi yok. İlk kontrol BT / terminal aktarımındadır."
        )
        records = []
    open_status = [
        "Eksik kart",
        "Açıklama bekliyor",
        "Görev saati bekliyor",
        "İzin / kart çakışması",
    ]
    pending_days = {
        v["key"] for v in s["correction"].values() if v["status"] == "Bekliyor"
    }

    def needs_explanation(r):
        return (
            r["Durum"] in open_status
            and f"{r['Sicil']}/{r['Tarih']}" not in pending_days
        )

    exceptions = [r for r in records if needs_explanation(r)]
    pending = [
        l for l in s["leave"].values() if l["emp"] in scope and l["status"] == "Talep"
    ]
    a, b, c = st.columns(3)
    a.metric("Görünen personel", len(scope))
    b.metric("Önceki günün istisnaları", len(exceptions))
    c.metric("Onay bekleyen talep", len(pending))
    st.subheader("Önceki günün iş listesi")
    task_rows(
        [{**r, "Sorumlu": r["Departman"]} for r in exceptions],
        "gun",
        "Kart hareketleri",
    )
    if pending:
        st.subheader("Karar bekleyen izinler")
        task_rows(
            [
                {"Sicil": v["emp"], "Belge": k, "Durum": v["kind"], "Tarih": v["start"]}
                for k, v in s["leave"].items()
                if v["emp"] in scope and v["status"] == "Talep"
            ],
            "onay",
            "İzinler ve belgeler",
        )
    due = [
        {
            "Sicil": item["emp"],
            "Belge": key,
            "Tarih": item["end"],
            "Durum": item["kind"],
        }
        for key, item in s["leave"].items()
        if item["emp"] in scope
        and item["status"] == "Onaylandı"
        and (role == "İK" or can_confirm_usage(item))
        and item["end"] < clock.isoformat()
    ]
    if due:
        st.subheader("Fiilî kullanımı kesinleştirilecek kayıtlar")
        task_rows(
            sorted(due, key=lambda row: row["Tarih"]), "kullanim", "İzinler ve belgeler"
        )
    corrections = [
        {
            "Sicil": v["key"].split("/")[0],
            "Tarih": v["key"].split("/")[1],
            "Belge": k,
            "Durum": "Bekliyor",
        }
        for k, v in s["correction"].items()
        if v["status"] == "Bekliyor" and v["key"].split("/")[0] in scope
    ]
    if corrections:
        st.subheader("Karar bekleyen kart düzeltmeleri")
        task_rows(corrections, "kartonay", "Kart hareketleri")
    with st.expander("Önceki günlerden devreden açıklar"):
        since = st.date_input(
            "Takip başlangıcı",
            max(date(2026, 1, 1), clock - timedelta(days=14)),
            max_value=clock,
        )
        unresolved = []
        infra = []
        for day in days(since, clock - timedelta(days=2)):
            if schedule(day) and not any(
                k.endswith("/" + str(day))
                and people[k.split("/")[0]]["company"] == company
                for k in s["raw"]
            ):
                infra.append(
                    {
                        "Sorumlu": "BT",
                        "Tarih": str(day),
                        "Görev": "Terminal aktarımını kontrol et",
                        "Durum": "Bekliyor",
                    }
                )
                continue
            for who in scope:
                rec = daily(s, idx, who, day, clock)
                if needs_explanation(rec):
                    unresolved.append(
                        {
                            "Tarih": str(day),
                            "Sicil": who,
                            "Çalışan": people[who]["name"],
                            "Açık": rec["Durum"],
                            "Birim": people[who]["dept"],
                            "Takip": "Müdür / vekil"
                            if day < clock - timedelta(days=1)
                            else "Çalışan ve amir",
                        }
                    )
        table(infra)
        task_rows(unresolved, "onceki", "Kart hareketleri")
    st.subheader("İmzalı aslı beklenen belgeler")
    task_rows(
        [
            {
                "Belge": k,
                "Sicil": v["emp"],
                "Tarih": v["end"],
                "Durum": "İmzalı asıl teslimi",
            }
            for k, v in s["leave"].items()
            if v["emp"] in scope
            and v["status"] in ("Onaylandı", "Kullanıldı")
            and (
                not v["request_signed"]
                or v["status"] == "Kullanıldı"
                and not v["use_signed"]
            )
        ],
        "asillar",
        "İzinler ve belgeler",
    )


def personnel():
    header("Personel listele", "Şirket ve birim kapsamı seçili role göre uygulanır.")
    query = st.text_input("Ad veya sicil ara")
    table(
        [
            {
                "Sicil": k,
                "Ad soyad": v["name"],
                "Şirket": v["company"],
                "Departman": v["dept"],
                "Grup": v["group"],
                "Aktif": v["active"],
                "İzin bakiyesi": balance(s, k),
            }
            for k, v in scope.items()
            if query.casefold() in label(k).casefold()
        ]
    )
    e = choose_employee()
    st.caption("Seçili personelin ekranına git")
    a, b = st.columns(2)
    for col, target in [(a, "İzinler ve belgeler"), (b, "Kart hareketleri")]:
        col.button(target, on_click=jump, args=(target, e))
    if role == "İK":
        with st.expander("Toplu işlem ve tatil takvimi"):
            when = st.date_input("Takvim günü", clock, key="bulkdate")
            event = st.selectbox(
                "Toplu işlem türü", ["Resmî tatili görüntüle", "İdari izin aç"]
            )
            targets = st.multiselect(
                "Kapsamdaki birimler", DEPTS, default=DEPTS, filter_mode="contains"
            )
            batch = [
                k for k, v in scope.items() if v["dept"] in targets and v["active"]
            ]
            st.write(f"{len(batch)} aktif çalışan · yıllık izin bakiyesi etkisi 0 gün")
            if event == "Resmî tatili görüntüle":
                st.write("Takvimdeki resmî tatil süresi (gün)", HOL.get(when, 0))
                st.caption(
                    "Takvim tüm personelde otomatik uygulanır. 28 Ekim tatili 13.00’te başlar."
                )
            elif st.button("Birimlere idari izin talebi oluştur"):
                units = day_units(when, when, "Tam gün")
                allow(bool(units) and bool(batch), "İş günü ve birim seçin.")
                check_open(s, company, units)
                changes = []
                for who in batch:
                    record = dict(
                        emp=who,
                        kind="İdari izin",
                        start=str(when),
                        end=str(when),
                        part="Tam gün",
                        plan=units,
                        actual={},
                        reason="Toplu idari izin",
                        road=False,
                        status="Talep",
                        request_signed=False,
                        use_signed=False,
                        advance=False,
                        requested_by=actor,
                        person_snapshot=people[who],
                    )
                    if not any(
                        v["emp"] == who
                        and v["status"] not in ("İptal", "Reddedildi")
                        and overlap(v, record)
                        for v in s["leave"].values()
                    ):
                        record["plan_balance"] = balance_fields(
                            balance(s, who), units, record["kind"]
                        )
                        changes.append(("leave", new_id(who), record))
                allow(bool(changes), "Kapsamdaki çalışanlarda zaten kayıt var.")
                save("Toplu idari izin", changes)
    if role == "İK":
        with st.expander("Yıllık izin hak edişi"):
            yr = st.number_input("Hak ediş yılı", 2026, 2027, clock.year)
            units = st.number_input("Kontrol edilen hak ediş (gün)", 1, 60, 14)
            basis = st.text_input("Kıdem, yaş veya sözleşme dayanağı")
            if st.button("Hak edişi işle"):
                key = e + "/" + str(yr)
                allow(
                    key not in s["accrual"] and bool(basis.strip()),
                    "Yıl zaten işlendi veya dayanak eksik.",
                )
                save(
                    "Hak ediş işlendi",
                    [("accrual", key, dict(emp=e, units=units, reason=basis))],
                )
        with st.expander("Personel bilgisini düzelt"):
            name = st.text_input("Ad soyad", people[e]["name"], key=e + "name")
            if st.button("Ad düzeltmesini kaydet"):
                allow(bool(name.strip()), "Ad boş olamaz.")
                save(
                    "Personel adı düzeltildi",
                    [("person", e, {**people[e], "name": name.strip()})],
                )


def jump(target, e, doc=None, day=None):
    st.session_state["Çalışma alanı"] = target
    st.session_state["route"] = (target, e, doc, day)


def consume_route(target):
    route = st.session_state.pop("route", None)
    if route and route[0] == target and route[1] in scope:
        st.session_state["employee"] = route[1]
        return route[1:]
    return None


def leave_page():
    header("İzinler ve belgeler", "Talep → amir kararı → fiilî kullanım → imzalı asıl")
    route = consume_route("İzinler ve belgeler")
    if route:
        st.session_state["leave_dept"] = people[route[0]]["dept"]
        if route[1]:
            st.session_state[route[0] + "doc"] = route[1]
            picked = s["leave"].get(route[1], {})
            if (
                picked.get("status") == "Kullanıldı"
                and picked.get("request_signed")
                and not picked.get("use_signed")
            ):
                st.session_state["form-" + route[1]] = "Kullanım belgesi"
    departments = ["Tümü"] + sorted({p["dept"] for p in scope.values()}, key=tr_key)
    if st.session_state.get("leave_dept") not in departments:
        st.session_state["leave_dept"] = "Tümü"
    selected = st.selectbox(
        "Departman", departments, key="leave_dept", filter_mode="contains"
    )
    e = choose_employee(
        options=[
            i for i in scope if selected == "Tümü" or people[i]["dept"] == selected
        ]
    )
    p = people[e]
    a, b = st.columns(2)
    a.metric("Güncel bakiye", f"{balance(s, e):g} gün")
    b.metric("Onaylı, kullanımı beklenen yıllık izin", f"{reserved(s, e):g} gün")
    if role in ("İK", "Çalışan") and p["active"]:
        with st.expander("Yeni talep oluştur"):
            kind = st.selectbox("Tür", TYPES)
            c1, c2 = st.columns(2)
            a = c1.date_input("İlk gün", clock)
            b = c2.date_input("Son izin günü (dahil)", clock)
            part = st.selectbox("Gün bölümü", ["Tam gün", "Sabah", "Öğleden sonra"])
            road = st.checkbox("Ücretsiz yol izni talep ediyorum")
            reason = st.text_input("Açıklama / dış görev iş emri", max_chars=250)
            plan = day_units(a, b, part)
            if kind == "Dış görev" and part == "Tam gün":
                plan = {str(d): 1 for d in days(a, b)}
            st.caption(
                f"Planlanan {sum(plan.values()):g} gün. Cumartesi ve pazar yıllık izinden düşülmez."
            )
            if kind == TYPES[0] and (a - clock).days < 30:
                st.caption(
                    "Yıllık izin için bir ay önceden yazılı bildirim kuralını ve somut talebi kontrol edin."
                )
            if st.button("Talebi gönder"):
                allow(bool(plan), "Bu tarihte seçili tür için iş günü yok.")
                check_open(s, company, plan)
                new = dict(
                    emp=e,
                    kind=kind,
                    start=str(a),
                    end=str(b),
                    part=part,
                    plan=plan,
                    actual={},
                    reason=reason,
                    road=road,
                    person_snapshot=p,
                    status="Talep",
                    request_signed=False,
                    use_signed=False,
                    advance=False,
                    requested_by=actor,
                    request_date=str(clock),
                )
                allow(
                    not any(
                        v["emp"] == e
                        and v["status"] not in ("İptal", "Reddedildi")
                        and overlap(v, new)
                        for v in s["leave"].values()
                    ),
                    "Çakışan izin veya görev var.",
                )
                new["plan_balance"] = balance_fields(balance(s, e), plan, kind)
                save("Talep oluşturuldu", [("leave", new_id(e), new)])
    entries = {k: v for k, v in s["leave"].items() if v["emp"] == e}
    if not entries:
        st.caption("Bu personelde belge yok.")
        return

    def doc_row(k):
        v = entries[k]
        return f"{badge(v['status'])}　 **{v['kind']}**　 {v['start']} → {v['end']}　 ·　Plan {sum(v['plan'].values()):g} / Fiilî {sum(v['actual'].values()):g} gün　 ·　{k}"

    k = st.radio(
        "İşlem yapılacak belge",
        list(reversed(entries)),
        format_func=doc_row,
        key=e + "doc",
    )
    l = entries[k]

    def update(action, **kw):
        if not set(kw).issubset({"request_signed", "use_signed"}):
            check_open(s, company, l["plan"])
        save(action, [("leave", k, {**l, **kw})])

    if (
        manager
        and (p["group"] != "Teknik servis" or role == "Teknik servis müdürü")
        and l["status"] == "Talep"
    ):
        need = l["kind"] == TYPES[0] and balance(s, e) - reserved(s, e) < sum(
            l["plan"].values()
        )
        adv = (
            st.checkbox("Eksiye geçecek bakiye için avans izin onayı")
            if need
            else False
        )
        c1, c2 = st.columns(2)
        if c1.button("Talebi onayla"):
            allow(not need or adv, "Avans izin onayı gerekiyor.")
            update("Amir onayı", status="Onaylandı", advance=adv, approved_by=actor)
        if c2.button("Talebi reddet"):
            update("Amir reddi", status="Reddedildi")
    if l["status"] in ("Onaylandı", "Kullanıldı") and role == "İK":
        if not l["request_signed"] and st.button("Talebin imzalı aslı teslim alındı"):
            update("Talep aslı alındı", request_signed=True)
        if (
            l["status"] == "Kullanıldı"
            and not l["use_signed"]
            and st.button("Kullanım belgesinin imzalı aslı teslim alındı")
        ):
            update("Kullanım aslı alındı", use_signed=True)
    if can_confirm_usage(l):
        eligible = [d for d in l["plan"] if d < str(clock)]
        used = st.multiselect(
            "Fiilen kullanılan günler (erken dönüşte kalanları çıkarın)",
            eligible,
            default=eligible,
            key=k + "used",
        )
        half = st.multiselect(
            "Yalnız yarım gün kullanılan tarihler",
            [d for d in used if l["plan"][d] == 1],
            key=k + "half",
        )
        if st.button("Fiilî kullanımı kesinleştir"):
            allow(bool(used), "Hiç kullanılmadıysa gerekçeli iptal girin.")
            actual_days = {d: 0.5 if d in half else l["plan"][d] for d in used}
            update(
                "Fiilî kullanım",
                actual_balance=balance_fields(balance(s, e), actual_days, l["kind"]),
                status="Kullanıldı",
                actual=actual_days,
                confirmed_by=actor,
                confirmed_date=str(clock),
            )
    if (manager or role == "Çalışan" and l["status"] == "Talep") and l[
        "status"
    ] not in ("İptal", "Reddedildi"):
        with st.expander("Gerekçeli iptal"):
            why = st.text_input("İptal gerekçesi")
            if st.button("Kaydı iptal et"):
                allow(bool(why.strip()), "Gerekçe gerekli.")
                update("Gerekçeli iptal", status="İptal", cancel_reason=why)
    if l["status"] not in ("İptal", "Reddedildi"):
        doc = st.radio(
            "Belge görünümü",
            ["Talep formu"]
            + (["Kullanım belgesi"] if l["status"] == "Kullanıldı" else []),
            horizontal=True,
            key="form-" + k,
        )
        actual = doc == "Kullanım belgesi"
        title = l["kind"] + " " + ("kullanım belgesi" if actual else "talep formu")
        if ("actual_balance" if actual else "plan_balance") not in l:
            l = {**legacy_balances(path, k, e), **l}
        rows = fields(k, l, l.get("person_snapshot", p), actual)
        components.html(print_html(title, rows), height=470, scrolling=True)
        st.download_button(
            "PDF indir",
            pdf(title, rows),
            file_name=k + ("-kullanim" if actual else "-talep") + ".pdf",
            mime="application/pdf",
        )


def move_month(offset):
    d = st.session_state.card_day
    m = d.replace(day=1)
    st.session_state.card_day = (
        (m - timedelta(days=1)).replace(day=1)
        if offset < 0
        else (m + timedelta(days=32)).replace(day=1)
    )


def card_timeline(emp):
    d = st.session_state.setdefault("card_day", clock - timedelta(days=1))
    first = d.replace(day=1)
    end = d.replace(day=monthrange(d.year, d.month)[1])
    prev, center, nxt = st.columns([1, 3, 1])
    prev.button("‹ Önceki ay", on_click=move_month, args=(-1,))
    center.markdown(
        f"**{['Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık'][d.month - 1]} {d.year}**"
    )
    nxt.button("Sonraki ay ›", on_click=move_month, args=(1,))
    styles = [
        """
        .st-key-vardiya_seridi [data-testid="stHorizontalBlock"] {
            flex-wrap:nowrap !important; overflow-x:auto; padding:4px 2px 10px; gap:3px;
        }
        .st-key-vardiya_seridi [data-testid="stElementContainer"] {flex-shrink:0}
        .st-key-vardiya_seridi button {height:6.5rem; border-radius:4px; text-align:left;
            justify-content:flex-start; align-items:flex-start; padding:6px}
        .st-key-vardiya_seridi button p {font-size:.78rem; line-height:1.35}
        .st-key-vardiya_seridi button:hover {background-color:#244457 !important;color:white !important}
        .st-key-vardiya_seridi button:hover * {color:white !important}
        .st-key-vardiya_seridi button:focus-visible {outline:3px solid #2772bd;outline-offset:1px}
    """
    ]
    with st.container(key="vardiya_seridi"):
        with st.container(horizontal=True):
            for day in days(first, end):
                record = daily(s, idx, emp, day, clock)
                status = record["Durum"]
                key = f"vardiya_{day:%Y%m%d}"
                outline = "box-shadow:inset 0 0 0 3px #1768a0;" if day == d else ""
                styles.append(f".st-key-{key} button {{ {tint(status)}; {outline} }}")
                weekday = ("Pt", "Sa", "Ça", "Pe", "Cu", "Ct", "Pa")[day.weekday()]
                lines = [f"**{day:%d} {weekday}**", status]
                if record["Giriş / çıkış"]:
                    lines.append(record["Giriş / çıkış"])
                st.button(
                    "  \n".join(lines),
                    key=key,
                    width=140,
                    on_click=st.session_state.__setitem__,
                    args=("card_day", day),
                    help=f"{day:%d.%m.%Y} · {status}",
                )
    st.html("<style>" + "".join(styles) + "</style>")
    st.caption(f"Seçili vardiya · {d:%d.%m.%Y} · {label(emp)}")
    return d


def cards():
    header(
        "Kart hareketleri",
        "Terminal kaydı korunur. Manuel beyan ve müdür kararı ayrı satırlarda izlenir.",
    )
    if role == "İK":
        with st.expander("Terminal CSV aktarımı"):
            from imports import import_terminal

            example = (
                "sicil,tarih,giris,cikis,terminal\n"
                + next(iter(scope))
                + ",2026-12-05,07:30,16:30,T01\n"
            )
            st.download_button(
                "Örnek CSV indir", example.encode("utf-8-sig"), "terminal.csv"
            )
            upload = st.file_uploader("Tamamlanmış vardiya çiftleri", type="csv")
            if upload and st.button("Ham hareketleri al"):
                changes = import_terminal(upload.getvalue(), s, company, clock)
                if changes:
                    save("Terminal içe aktarımı", changes)
                else:
                    st.info("Yeni hareket bulunmadı.")
    route = consume_route("Kart hareketleri")
    e = choose_employee()
    if route and route[2]:
        st.session_state["card_day"] = date.fromisoformat(route[2])
        if route[1]:
            st.session_state["cor-" + e + "/" + route[2]] = route[1]
    d = card_timeline(e)
    key = f"{e}/{d}"
    raw = s["raw"].get(key, {})
    table(
        [
            {"Ham giriş": a, "Ham çıkış": b, "Kaynak": raw["source"]}
            for a, b in raw.get("pairs", [])
        ]
    )
    r = daily(s, idx, e, d, clock)
    st.write(
        "**Puantajda esas alınan hareket**",
        r["Giriş / çıkış"] or "—",
        f"· {r['Durum']}",
    )
    requests = {k: v for k, v in s["correction"].items() if v["key"] == key}
    selected_request = None
    if requests:

        def correction_row(k):
            v = requests[k]
            return f"{badge(v['status'])}　{k}　 ·　{v['pairs']}　 ·　Dış görev {v['field']:g} sa　 ·　{v['reason']}　 ·　{v['by']}"

        selected_request = st.radio(
            "Kart beyanı",
            list(reversed(requests)),
            format_func=correction_row,
            key="cor-" + key,
        )
    if role in ("Çalışan", "İK"):
        default = "\n".join(
            a + "-" + b for a, b in idx[1].get(key, raw).get("pairs", [])
        )
        txt = st.text_area(
            "Fiilî giriş-çıkış çiftleri · her satır SS:DD-SS:DD",
            default,
            key=key + "pairs",
        )
        field = st.number_input(
            "Onaya sunulan dış görev süresi (saat)", 0.0, 16.0, 0.0, 0.25
        )
        why = st.text_input("Düzeltmenin dayanağı / servis iş emri")
        if st.button("Düzeltmeyi onaya gönder"):
            check_open(s, company, [d])
            allow(d <= clock, "Gelecek güne hareket eklenemez.")
            allow(
                not any(v["status"] == "Bekliyor" for v in requests.values()),
                "Önce açık talebi sonuçlandırın.",
            )
            pairs = []
            for line in txt.splitlines():
                pair = [x.strip() for x in line.split("-")]
                allow(
                    len(pair) == 2 and all(pair),
                    "Her satırda tam bir giriş-çıkış çifti girin.",
                )
                pairs.append(pair)
            h = hours(pairs)
            allow(
                h + field <= 24 and bool(why.strip()),
                "Süre veya gerekçeyi kontrol edin.",
            )
            save(
                "Kart düzeltme beyanı",
                [
                    (
                        "correction",
                        new_id(e),
                        dict(
                            key=key,
                            pairs=pairs,
                            field=field,
                            reason=why,
                            by=actor,
                            status="Bekliyor",
                        ),
                    )
                ],
            )
    pending = [k for k, v in requests.items() if v["status"] == "Bekliyor"]
    if (
        manager
        and (people[e]["group"] != "Teknik servis" or role == "Teknik servis müdürü")
        and selected_request in pending
    ):
        k = selected_request
        decision = st.radio("Karar", ["Onaylandı", "Reddedildi"], horizontal=True)
        if st.button("Hareket kararını kaydet"):
            check_open(s, company, [d])
            allow(requests[k]["by"] != actor, "Kendi beyanınızı onaylayamazsınız.")
            save(
                "Kart kararı",
                [
                    (
                        "correction",
                        k,
                        {**requests[k], "status": decision, "approved_by": actor},
                    )
                ],
            )


def payroll():
    header("Aylık puantaj", "Takvim, günlük hareket ve muhasebe dökümü")
    start = month_picker()
    period = str(start)[:7]
    lockkey = company + "/" + period
    closure = s["close"].get(lockkey, {})
    locked = closure if closure.get("locked") else None
    dep = st.selectbox(
        "Departman filtresi",
        ["Tümü"] + sorted({v["dept"] for v in scope.values()}),
        filter_mode="contains",
    )
    subset = [e for e, v in scope.items() if dep == "Tümü" or v["dept"] == dep]
    records = timeline_data(start, subset)
    frame = pd.DataFrame(records)
    if frame.empty:
        return
    grid = frame.copy()
    grid["Gün"] = grid.Tarih.str[-2:]
    grid["Hücre"] = grid.apply(
        lambda r: (
            r["Durum"] + (" · " + r["Giriş / çıkış"] if r["Giriş / çıkış"] else "")
        ),
        axis=1,
    )
    wide = grid.pivot(index=["Sicil", "Ad soyad"], columns="Gün", values="Hücre")

    wide = wide.reindex([(i, people[i]["name"]) for i in subset])
    st.dataframe(wide.style.map(tint), height=350, width="stretch")
    emp = st.selectbox(
        "Günlük ayrıntı · personel", subset, format_func=label, filter_mode="contains"
    )
    table(frame[frame.Sicil == emp])
    nums = ["Kart saati", "Dış görev saati", "Eksik saat", "%50 adayı", "%100 adayı"]
    summary = frame.groupby(
        ["Şirket", "Sicil", "Ad soyad", "Grup"], sort=False, as_index=False
    )[nums].sum()
    openrows = frame[
        frame.Durum.isin(
            [
                "Eksik kart",
                "Açıklama bekliyor",
                "Görev saati bekliyor",
                "İzin / kart çakışması",
            ]
        )
    ]
    with st.expander("Fazla çalışma imza dökümü"):
        rows = frame[
            (frame.Sicil == emp)
            & ((frame["%50 adayı"] > 0) | (frame["%100 adayı"] > 0))
        ]
        if len(rows):
            details = [
                ("İşveren", company),
                ("Çalışan", label(emp)),
                ("Dönem", period),
            ] + [
                (
                    r["Tarih"],
                    f"%50 adayı {r['%50 adayı']:g} saat / %100 adayı {r['%100 adayı']:g} saat",
                )
                for _, r in rows.iterrows()
            ]
            st.download_button(
                "Kontrol ve imza için PDF",
                pdf("Fazla çalışma saat dökümü", details),
                emp + "-" + period + ".pdf",
            )
        else:
            st.caption("Seçilen personelde fazla çalışma adayı yok.")
    if role not in ("İK", "Muhasebe"):
        return
    st.caption(
        "Katsayıları muhasebe uygular. Sütunlar örnek vardiya politikasına göre inceleme adaylarıdır."
    )
    if locked:
        st.success("Kesin şirket dosyası · " + locked["version"])
        st.download_button(
            "Kapanmış şirket Excel’ini indir",
            base64.b64decode(locked["file"]),
            company + "-" + period + "-kesin.xlsx",
        )
        if role == "Muhasebe" and not locked.get("reopen"):
            reason = st.text_input("Dönemi yeniden açma gerekçesi")
            if st.button("İK onayına açma talebi gönder"):
                allow(bool(reason.strip()), "Gerekçe girin.")
                save(
                    "Dönemi açma talebi",
                    [("close", lockkey, {**locked, "reopen": reason})],
                )
        if role == "İK" and locked.get("reopen"):
            st.write("Yeniden açma talebi", locked["reopen"])
            if st.button("Dönemi düzeltmeye aç"):
                prior = locked.get("previous", []) + [
                    {"version": locked["version"], "file": locked["file"]}
                ]
                save(
                    "Dönem gerekçeyle açıldı",
                    [
                        (
                            "close",
                            lockkey,
                            dict(locked=False, previous=prior, reason=locked["reopen"]),
                        )
                    ],
                )
    for old in closure.get("previous", []):
        st.download_button(
            "Önceki kesin dosya · " + old["version"],
            base64.b64decode(old["file"]),
            company + "-" + period + "-" + old["version"] + ".xlsx",
        )
    if st.button("Seçili kapsam için Excel hazırla"):
        # Haftalık çalışma kontrolünde ayın sınırını kesen haftalar tamamlanır.
        first = start - timedelta(days=start.weekday())
        last = start.replace(day=monthrange(start.year, start.month)[1])
        end = last + timedelta(days=6 - last.weekday())
        weekly = []
        for who in subset:
            for week in days(first, end):
                if week.weekday() != 0:
                    continue
                detail = [
                    daily(s, idx, who, dt, clock)
                    for dt in days(week, week + timedelta(days=6))
                ]
                total = round(
                    sum((r["Kart saati"] or 0) + r["Dış görev saati"] for r in detail),
                    2,
                )
                uncertain = any(
                    r["Tarih"] >= str(clock)
                    or r["Durum"]
                    in (
                        "Açıklama bekliyor",
                        "Eksik kart",
                        "İzin / kart çakışması",
                        "Görev saati bekliyor",
                        "Gelecek",
                        "Açık vardiya",
                    )
                    for r in detail
                )
                weekly.append(
                    {
                        "Şirket": company,
                        "Sicil": who,
                        "Hafta başlangıcı": str(week),
                        "Hafta sonu": str(week + timedelta(days=6)),
                        "Kart ve dış görev": total,
                        "45 saat üzeri kontrol": max(0, total - 45),
                        "Kontrol": "Eksik veya açık gün var" if uncertain else "Tamam",
                    }
                )
        data = excel(
            {
                "Personel özeti": summary.to_dict("records"),
                "Günlük puantaj": records,
                "Haftalık kontrol": weekly,
                "İstisnalar": openrows.to_dict("records"),
                "Takvim": wide.reset_index().to_dict("records"),
            }
        )
        st.session_state["xlsx"] = (revision, lockkey, dep, role, str(clock), data)
    x = st.session_state.get("xlsx")
    if x and x[:5] == (revision, lockkey, dep, role, str(clock)):
        st.download_button(
            "Aylık puantaj Excel indir", x[5], company + "-" + period + "-taslak.xlsx"
        )
        if (
            not locked
            and role == "Muhasebe"
            and dep == "Tümü"
            and st.button("Dönemi kilitle ve kesin dosyayı sakla")
        ):
            allow(
                period < str(clock)[:7] and openrows.empty,
                "Ay tamamlanmalı ve açık kart/görev istisnaları çözülmeli.",
            )
            allow(
                not any(
                    v["status"] == "Bekliyor"
                    and v["key"].split("/")[0] in scope
                    and v["key"].split("/")[1][:7] == period
                    for v in s["correction"].values()
                ),
                "Açık düzeltmeler var.",
            )
            allow(
                not any(
                    v["emp"] in scope
                    and v["status"] in ("Talep", "Onaylandı")
                    and any(d.startswith(period) for d in v["plan"])
                    for v in s["leave"].values()
                ),
                "Fiilî kullanımı veya kararı bekleyen talepler var.",
            )
            save(
                "Dönem kapatıldı",
                [
                    (
                        "close",
                        lockkey,
                        dict(
                            locked=True,
                            previous=closure.get("previous", []),
                            version=f"V{1 + len(closure.get('previous', []))}-{revision}",
                            file=base64.b64encode(x[5]).decode(),
                        ),
                    )
                ],
            )


def meals():
    header(
        "Mesai yemeği", "Departman bildirimi, Sardunya siparişi ve sonradan gelen fark"
    )
    d = st.date_input("Yemek tarihi", clock)
    prefix = f"{company}/{d}/"
    dep = dept or st.selectbox("Bildirim birimi", DEPTS, filter_mode="contains")
    key = prefix + dep
    if manager:
        choices = [k for k, v in scope.items() if v["active"]]
        prev = s["meal"].get(key, {})
        planned = st.multiselect(
            "Mesaiye kalacaklar",
            choices,
            default=[x for x in prev.get("plan", []) if x in choices],
            format_func=label,
            filter_mode="contains",
        )
        if st.button("Birim bildirimini kaydet (boş seçim = 0 kişi)"):
            save("Yemek bildirimi", [("meal", key, dict(plan=planned))])
    records = []
    for dp in [dept] if dept else DEPTS:
        v = s["meal"].get(prefix + dp)
        records.append(
            {
                "Birim": dp,
                "Bildirim": "Tamam" if v is not None else "Bekleniyor",
                "Yemek": len(v["plan"]) if v else 0,
            }
        )
    table(records)
    total = sum(r["Yemek"] for r in records)
    order = s["orders"].get(prefix, {})
    st.write(
        "Bildirilen",
        total,
        "· Son sipariş",
        order.get("count", 0),
        "· Fark",
        total - order.get("count", 0),
    )
    if role == "İdari işler":
        ref = st.text_input("Sardunya teyit bilgisi")
        if st.button("Teyit edilen siparişi kaydet"):
            allow(bool(ref.strip()), "Tedarikçi teyidini girin.")
            save(
                "Sardunya sipariş teyidi",
                [("orders", prefix, dict(count=total, ref=ref))],
            )


TASKS = {
    "İşe giriş": {
        "Evrak dosyası": "İK",
        "SGK alındısı": "Muhasebe",
        "İSG ve erişim teyidi": "İdari işler",
    },
    "İşten çıkış": {
        "Yetkili ayrılış kararı ve evrak": "İK",
        "Hakediş ve SGK alındısı": "Muhasebe",
        "Erişim ve kart kapatma": "İdari işler",
        "Zimmet kontrolü": "Depo",
    },
}


def cases():
    header("Giriş ve çıkış", "İşlem dosyası, görev sahibi ve alındı takibi")
    if role == "İK":
        kind = st.radio("İşlem", list(TASKS), horizontal=True)
        e = choose_employee() if kind == "İşten çıkış" else None
        generation = sum(
            v["kind"] == "İşe giriş" and v["company"] == company
            for v in s["cases"].values()
        )
        form_key = f"giris-{company}-{generation}"
        name = (
            st.text_input("Yeni çalışanın kurgusal adı", key=form_key + "-name")
            if not e
            else ""
        )
        dp = (
            st.selectbox(
                "Yeni çalışan birimi",
                DEPTS,
                index=None,
                filter_mode="contains",
                key=form_key + "-dept",
            )
            if not e
            else people[e]["dept"]
        )
        d = st.date_input(
            "İşlem tarihi",
            None if not e else clock,
            key=form_key + "-date" if not e else "exit-date",
        )
        if st.button("İşlem dosyası aç"):
            allow(
                bool(e or name.strip()) and dp and d,
                "Ad, birim ve işlem tarihini tamamlayın.",
            )
            if e:
                allow(
                    people[e]["active"]
                    and not any(
                        v["emp"] == e and not v["closed"] for v in s["cases"].values()
                    ),
                    "Çalışan pasif veya açık dosyası var.",
                )
            employee_id = e or "Y" + uid()
            k = new_id(employee_id)
            save(
                "Özlük işlemi açıldı",
                [
                    (
                        "cases",
                        k,
                        dict(
                            emp=employee_id,
                            name=name or people[e]["name"],
                            company=company,
                            dept=dp,
                            kind=kind,
                            date=str(d),
                            done={},
                            closed=False,
                        ),
                    )
                ],
            )
    items = {
        k: v
        for k, v in s["cases"].items()
        if v["company"] == company
        and (role == "İK" or role in TASKS[v["kind"]].values())
    }
    if not items:
        return
    k = st.radio(
        "Dosya",
        sorted(items, key=lambda k: tr_key(items[k]["name"])),
        format_func=lambda k: items[k]["name"] + " · " + items[k]["kind"] + " · " + k,
    )
    v = items[k]
    tasks = TASKS[v["kind"]]
    table(
        [
            {
                "Sorumlu": r,
                "Sicil": v["emp"],
                "Görev": t,
                "Teyit": v["done"].get(t, "—"),
                "Durum": "Tamam" if t in v["done"] else "Bekliyor",
            }
            for t, r in tasks.items()
            if role == "İK" or role == r
        ]
    )
    if v["closed"]:
        st.info(f"Dosya kapalı · {v['kind']} tarihi {v['date']}")
        return
    if role == "İK" and v["kind"] == "İşe giriş" and v["date"] > str(clock):
        st.caption(
            f"Başlangıç {v['date']} · Teyitler tamamlandığında dosya bugün kapatılabilir. Personel ve ilk zimmet başlangıç tarihinde listelenir."
        )
    left = [t for t, r in tasks.items() if r == role and t not in v["done"]]
    if left:
        t = st.selectbox("Görevim", left)
        ref = st.text_input("Belge/alındı referansı")
        if st.button("Görevi tamamla"):
            allow(bool(ref.strip()), "Referans girin.")
            save(
                "Özlük görevi tamamlandı",
                [("cases", k, {**v, "done": {**v["done"], t: ref}})],
            )
    if (
        not v["closed"]
        and tasks.keys() <= v["done"].keys()
        and role == "İK"
        and st.button("Dosyayı sonuçlandır")
    ):
        if v["kind"] == "İşten çıkış":
            allow(
                v["date"] <= str(clock),
                f"Çıkış tarihi {v['date']}. Geçerli tarih {clock}. Çıkış günü veya sonrasında sonuçlandırın.",
            )
        person = people.get(
            v["emp"],
            dict(
                name=v["name"],
                company=company,
                dept=v["dept"],
                group="Teknik servis"
                if v["dept"] == "Teknik Servis"
                else "Üretim"
                if v["dept"] in DEPTS[:2]
                else "Ofis",
                opening=0,
            ),
        )
        changes = [
            (
                "cases",
                k,
                {
                    **v,
                    "closed": True,
                    "initial_issue_pending": v["kind"] == "İşe giriş"
                    and "İlk zimmet" not in v["done"],
                },
            ),
            (
                "person",
                v["emp"],
                {
                    **person,
                    "active": v["kind"] == "İşe giriş",
                    ("start_date" if v["kind"] == "İşe giriş" else "end_date"): v[
                        "date"
                    ],
                },
            ),
        ]
        save("Özlük dosyası kapatıldı", changes)


def stock():
    header("Kıyafet ve zimmet", "Ortak fiziksel depo · kişi ve beden bazında hareket")
    pending_issues = {
        k: v
        for k, v in s["cases"].items()
        if v["company"] == company
        and v["closed"]
        and v.get("initial_issue_pending")
        and v["emp"] in scope
        and people[v["emp"]]["active"]
    }
    if pending_issues:
        st.subheader("İlk zimmet bekleyen personel")
        for case_id, case in pending_issues.items():
            employee = case["emp"]
            text = f"Depo / {employee} - {people[employee]['name']} - {case['date']} - İlk zimmet - {badge('Bekliyor')}"
            if role == "Depo":
                st.button(
                    text,
                    key=f"first-{case_id}",
                    on_click=st.session_state.__setitem__,
                    args=("employee", employee),
                )
            else:
                st.markdown(text)
    table(
        [
            {
                "Ürün / beden": k,
                "Mevcut": v["qty"],
                "Alt sınır": v["minimum"],
                "İkmal": v["qty"] <= v["minimum"],
            }
            for k, v in s["stock"].items()
        ]
    )
    if role == "Depo":
        item = st.selectbox("Ürün / beden", s["stock"])
        e = choose_employee()
        kind = st.selectbox("Depo hareketi", ["Teslim", "İade", "Stok girişi"])
        n = st.number_input("Adet", 1, 100, 1)
        ref = st.text_input("Teslim / giriş belgesi")
        if st.button("Stok hareketini kaydet"):
            allow(bool(ref.strip()), "Belge referansı girin.")
            v = s["stock"][item]
            delta = -n if kind == "Teslim" else n
            allow(v["qty"] + delta >= 0, "Yetersiz stok.")
            held = sum(
                (1 if z["kind"] == "Teslim" else -1) * z["qty"]
                for z in s["issues"].values()
                if z["emp"] == e and z["item"] == item and z["kind"] != "Stok girişi"
            )
            allow(kind != "İade" or n <= held, "Kişinin zimmetinden fazla iade.")
            save(
                "Depo " + kind,
                [
                    (
                        "cases",
                        cid,
                        {
                            **case,
                            "initial_issue_pending": False,
                            "initial_issue_ref": ref,
                        },
                    )
                    for cid, case in pending_issues.items()
                    if case["emp"] == e and kind == "Teslim"
                ]
                + [
                    ("stock", item, {**v, "qty": v["qty"] + delta}),
                    (
                        "issues",
                        new_id(e),
                        dict(
                            item=item,
                            emp=e if kind != "Stok girişi" else "",
                            kind=kind,
                            qty=n,
                            ref=ref,
                            company=company,
                        ),
                    ),
                ],
            )
    table([v for v in s["issues"].values() if v["company"] == company])


def audit():
    header(
        "İşlem geçmişi",
        "UTC işlem zamanı · orijinal ve yeni sürümler ardışık saklanır.",
    )
    from contextlib import closing

    with closing(connect(path)) as db:
        rows = db.execute(
            "SELECT seq,ts,actor,action,grp,item,payload FROM journal WHERE action!='Açılış' ORDER BY seq DESC"
        ).fetchall()
    out = []
    for r in rows:
        if company not in r["actor"] and r["actor"].split(" · ")[-1] not in scope:
            continue
        out.append(
            {
                "No": r["seq"],
                "Zaman": r["ts"],
                "Yapan": r["actor"],
                "İşlem": r["action"],
                "Kayıt": r["item"],
                "Veri": r["payload"] if r["grp"] != "close" else "Kapanış dosyası",
            }
        )
    table(out)


PAGES = [
    overview,
    personnel,
    leave_page,
    cards,
    payroll,
    meals,
    cases,
    stock,
    audit,
    lambda: st.markdown((ROOT / "KILAVUZ.md").read_text()),
]
workroles = ["İK", "Çalışan", "Birim müdürü", "Teknik servis müdürü", "Muhasebe"]
ACCESS = {
    "Aylık puantaj": workroles,
    "Kart hareketleri": workroles,
    "İzinler ve belgeler": workroles,
    "Genel bakış": workroles,
    "Personel listele": workroles,
    "Mesai yemeği": ["İK", "İdari işler", "Birim müdürü", "Teknik servis müdürü"],
    "Giriş ve çıkış": ["İK", "İdari işler", "Muhasebe", "Depo"],
    "Kıyafet ve zimmet": ["İK", "Depo"],
    "İşlem geçmişi": ["İK"],
}
if "notice" in st.session_state:
    st.success(st.session_state.pop("notice"))
try:
    allow(role in ACCESS.get(page, roles))
    if not scope and page not in ("Kılavuz", "Giriş ve çıkış"):
        st.info("Seçimde personel yok.")
        st.stop()
    PAGES[nav.index(page)]()
except ValueError as err:
    st.warning(str(err))
