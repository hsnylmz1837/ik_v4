from datetime import datetime
import unittest
import tempfile
from contextlib import closing
from io import BytesIO
from pathlib import Path
from datetime import date
import sqlite3
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest
from core import *
from imports import import_terminal
from reports import excel, pdf, fields


def widget(app, kind, label):
    return next(x for x in getattr(app, kind) if x.label == label)


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.db"
        init(self.path)
        self.s, self.rev = read(self.path)

    def test_calendar_people_cards(self):
        self.assertEqual(
            [
                sum(p["company"] == c for p in self.s["person"].values())
                for c in COMPANIES
            ],
            [100, 50, 9],
        )
        self.assertEqual(
            sum(day_units(date(2026, 12, 4), date(2026, 12, 6), "Tam gün").values()), 1
        )
        self.assertEqual(
            day_units(date(2026, 10, 28), date(2026, 10, 28), "Öğleden sonra"), {}
        )
        self.assertEqual(
            sum(day_units(date(2026, 10, 28), date(2026, 10, 28), "Sabah").values()),
            0.5,
        )
        self.assertEqual(balance(self.s, "P005"), -17)
        r = daily(self.s, index_data(self.s), "P003", date(2026, 12, 8), NOW)
        self.assertEqual((r["Kart saati"], r["Eksik saat"]), (6, 3))
        self.assertEqual(
            daily(self.s, index_data(self.s), "P001", NOW, NOW)["Eksik saat"], 0
        )

    def test_audit_import(self):
        data = b"sicil,tarih,giris,cikis,terminal\nP001,2026-12-05,08:00,16:00,T01"
        updates = import_terminal(data, self.s, COMPANIES[0], NOW)
        commit(self.path, self.rev, "test", "import", updates)
        self.assertRaises(
            ValueError, commit, self.path, self.rev, "test", "repeat", updates
        )
        state, _ = read(self.path)
        self.assertEqual(import_terminal(data, state, COMPANIES[0], NOW), [])
        with closing(connect(self.path)) as db:
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("DELETE FROM journal")

    def test_plan_projection_and_balances(self):
        from storage import legacy_balances

        k = "20261204-073000-P002"
        before = legacy_balances(self.path, k, "P002")
        self.assertEqual(
            before["actual_balance"], {"before": 20, "debit": 1, "after": 19}
        )
        future = "2026-12-11"
        l = {**self.s["leave"][k], "plan": {future: 1}, "actual": {}}
        for phase in ("Talep", "Onaylandı", "Reddedildi"):
            self.s["leave"][k] = {**l, "status": phase}
            r = daily(
                self.s, index_data(self.s), "P002", date.fromisoformat(future), NOW
            )
            self.assertEqual(
                r["Durum"],
                "Gelecek" if phase == "Reddedildi" else phase + " / Yıllık izin",
            )
            self.assertEqual(r["Eksik saat"], 0)
        self.assertEqual(balance_fields(20, {future: 1}, "Dış görev")["after"], 20)
        self.assertEqual(
            document_number(
                self.s, "P002", datetime.fromisoformat("2026-12-04T07:30:00")
            ),
            k + "-02",
        )

    def test_files(self):
        l = self.s["leave"]["20261204-073000-P002"]
        for actual in [False, True]:
            b = pdf(
                "Türkçe izin",
                fields("20261204-073000-P002", l, self.s["person"][l["emp"]], actual),
            )
            self.assertTrue(b.startswith(b"%PDF"))
        sheet = load_workbook(
            BytesIO(
                excel({"Günlük": [{"Sicil": "P001", "Eksik": 3.5, "Ad": "=FORMUL"}]})
            )
        ).active
        self.assertEqual(sheet["B2"].value, 3.5)
        self.assertEqual(sheet["C2"].data_type, "s")


class Workflow(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_file(
            str(Path(__file__).with_name("app.py")), default_timeout=60
        ).run()

    def run_widget(self, kind, label, val=None):
        w = widget(self.app, kind, label)
        if kind == "button":
            w.click()
        else:
            w.set_value(val)
        self.app.run()
        self.assertFalse(self.app.exception)

    def page(self, name):
        self.run_widget("radio", "Çalışma alanı", name)

    def role(self, name):
        self.run_widget("selectbox", "Deneme rolü", name)

    def test_leave_early_return(self):
        self.role("Çalışan")
        self.run_widget("selectbox", "Çalışan kimliği", "P001")
        self.page("İzinler ve belgeler")
        self.run_widget("date_input", "Son izin günü (dahil)", date(2026, 12, 11))
        self.run_widget("date_input", "İlk gün", date(2026, 12, 10))
        self.run_widget("button", "Talebi gönder")
        self.assertTrue(
            any(b.label == "PDF indir" for b in self.app.get("download_button"))
        )
        self.role("Birim müdürü")
        self.run_widget("selectbox", "Personel", "P001")
        self.run_widget("button", "Talebi onayla")
        self.page("Genel bakış")

        def tasks():
            return [
                b for b in self.app.button if (b.key or "").startswith("task-kullanim-")
            ]

        self.run_widget("date_input", "Senaryo tarihi", date(2026, 12, 11))
        self.assertFalse(tasks())
        self.run_widget("date_input", "Senaryo tarihi", date(2026, 12, 12))
        self.role("İK")
        self.assertEqual(len(tasks()), 1)
        self.role("Muhasebe")
        self.assertFalse(tasks())
        self.role("Birim müdürü")
        self.assertEqual(len(tasks()), 1)
        tasks()[0].click().run()
        self.assertFalse(self.app.exception)
        self.run_widget(
            "multiselect",
            "Fiilen kullanılan günler (erken dönüşte kalanları çıkarın)",
            ["2026-12-10"],
        )
        self.run_widget("button", "Fiilî kullanımı kesinleştir")
        self.run_widget("radio", "Belge görünümü", "Kullanım belgesi")
        self.assertEqual(self.app.metric[0].value, "19 gün")
        self.page("Genel bakış")
        self.assertFalse(tasks())

    def test_correction_and_close(self):
        self.role("Çalışan")
        self.run_widget("selectbox", "Çalışan kimliği", "P001")
        self.page("Kart hareketleri")
        self.run_widget(
            "text_area",
            "Fiilî giriş-çıkış çiftleri · her satır SS:DD-SS:DD",
            "07:30-17:30",
        )
        self.run_widget(
            "text_input", "Düzeltmenin dayanağı / servis iş emri", "Vardiya teyidi"
        )
        self.run_widget("button", "Düzeltmeyi onaya gönder")
        self.page("Genel bakış")
        self.assertFalse(
            any(
                (b.key or "").startswith(("task-gun-P001", "task-onceki-P001"))
                for b in self.app.button
            )
        )
        task = next(
            b for b in self.app.button if (b.key or "").startswith("task-kartonay-P001")
        )
        self.assertTrue(task.label.startswith("Birim Müdürü / P001"))
        self.assertTrue(task.label.endswith(":orange-background[Bekliyor]"))
        task.click().run()
        self.role("Birim müdürü")
        self.run_widget("selectbox", "Personel", "P001")
        self.run_widget("button", "Hareket kararını kaydet")
        path = (
            Path(gettempdir_for_test())
            / f"ik-demo-{self.app.session_state['sim']}.sqlite"
        )
        s, _ = read(path)
        self.assertEqual(s["raw"]["P001/2026-12-08"]["pairs"][0][1], "")
        self.assertEqual(
            daily(s, index_data(s), "P001", date(2026, 12, 8), NOW)["Kart saati"], 9
        )
        # Muhasebe kapanışı aynı veritabanına ikinci bir tarayıcı oturumundan yapılır.
        other = AppTest.from_file(
            str(Path(__file__).with_name("app.py")), default_timeout=60
        )
        other.session_state["sim"] = self.app.session_state["sim"]
        self.app = other.run()
        self.role("Muhasebe")
        self.page("Aylık puantaj")
        self.run_widget("selectbox", "Ay", 11)
        self.run_widget("button", "Seçili kapsam için Excel hazırla")
        self.run_widget("button", "Dönemi kilitle ve kesin dosyayı sakla")
        s, _ = read(path)
        self.assertRaises(ValueError, check_open, s, COMPANIES[0], ["2026-11-02"])

    def test_meal_and_stock(self):
        self.role("Birim müdürü")
        self.page("Mesai yemeği")
        self.run_widget("multiselect", "Mesaiye kalacaklar", ["P001"])
        self.assertFalse(
            any(w.label == "Yemek isteyenler" for w in self.app.multiselect)
        )
        self.run_widget("button", "Birim bildirimini kaydet (boş seçim = 0 kişi)")
        self.role("İdari işler")
        self.run_widget("text_input", "Sardunya teyit bilgisi", "DEMO-1")
        self.run_widget("button", "Teyit edilen siparişi kaydet")
        self.role("Depo")
        self.page("Kıyafet ve zimmet")
        self.run_widget("text_input", "Teslim / giriş belgesi", "Z-01")
        self.run_widget("button", "Stok hareketini kaydet")
        path = (
            Path(tempfile.gettempdir())
            / f"ik-demo-{self.app.session_state['sim']}.sqlite"
        )
        state, _ = read(path)
        self.assertEqual(state["stock"]["Ayakkabı / 42"]["qty"], 11)
        self.assertEqual(next(iter(state["orders"].values()))["count"], 1)

    def test_task_navigation_and_timeline(self):
        b = next(b for b in self.app.button if b.key.startswith("task-gun-P004-"))
        b.click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(widget(self.app, "selectbox", "Personel").value, "P004")
        self.assertEqual(self.app.session_state["card_day"], date(2026, 12, 8))
        self.app.button(key="vardiya_20261204").click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.session_state["card_day"], date(2026, 12, 4))
        self.run_widget("button", "‹ Önceki ay")
        self.assertEqual(self.app.session_state["card_day"], date(2026, 11, 1))

    def test_leave_task_target_and_filter(self):
        self.role("Çalışan")
        self.run_widget("selectbox", "Çalışan kimliği", "P002")
        self.page("İzinler ve belgeler")
        self.run_widget("button", "Talebi gönder")
        self.role("İK")
        self.page("Genel bakış")
        button = next(b for b in self.app.button if b.key.startswith("task-onay-P002-"))
        button.click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(widget(self.app, "selectbox", "Departman").value, "Montaj")
        self.assertEqual(widget(self.app, "selectbox", "Personel").value, "P002")
        self.assertRegex(
            widget(self.app, "radio", "İşlem yapılacak belge").value,
            r"^\d{8}-\d{6}-P002",
        )

    def test_onboarding_future_and_first_issue(self):
        self.page("Giriş ve çıkış")
        self.run_widget("text_input", "Yeni çalışanın kurgusal adı", "Ece Deneme")
        self.run_widget("selectbox", "Yeni çalışan birimi", "Kaynak")
        self.run_widget("date_input", "İşlem tarihi", date(2026, 12, 12))
        self.run_widget("button", "İşlem dosyası aç")
        self.assertEqual(
            widget(self.app, "text_input", "Yeni çalışanın kurgusal adı").value, ""
        )
        self.assertIsNone(widget(self.app, "selectbox", "Yeni çalışan birimi").value)
        self.assertIsNone(widget(self.app, "date_input", "İşlem tarihi").value)
        self.role("Depo")
        self.assertFalse(any(w.label == "Dosya" for w in self.app.radio))
        sim = self.app.session_state["sim"]

        def login(role, page):
            other = AppTest.from_file(
                str(Path(__file__).with_name("app.py")), default_timeout=60
            )
            other.session_state["sim"] = sim
            self.app = other.run()
            self.role(role)
            self.page(page)

        for role in ["Muhasebe", "İdari işler", "İK"]:
            login(role, "Giriş ve çıkış")
            df = self.app.dataframe[0].value
            if role != "İK":
                self.assertEqual(list(df["Sorumlu"]), [role])
            self.run_widget("text_input", "Belge/alındı referansı", role + " test")
            self.run_widget("button", "Görevi tamamla")
        self.run_widget("button", "Dosyayı sonuçlandır")
        login("Depo", "Kıyafet ve zimmet")
        self.assertFalse(
            any((b.key or "").startswith("first-") for b in self.app.button)
        )
        self.run_widget("date_input", "Senaryo tarihi", date(2026, 12, 12))
        b = next(b for b in self.app.button if (b.key or "").startswith("first-"))
        b.click().run()
        self.run_widget("text_input", "Teslim / giriş belgesi", "Z-101")
        self.run_widget("button", "Stok hareketini kaydet")
        self.assertFalse(
            any((b.key or "").startswith("first-") for b in self.app.button)
        )

    def test_pages(self):
        for page in [
            "Personel listele",
            "İzinler ve belgeler",
            "Kart hareketleri",
            "Aylık puantaj",
            "Mesai yemeği",
            "Giriş ve çıkış",
            "Kıyafet ve zimmet",
            "İşlem geçmişi",
            "Kılavuz",
        ]:
            self.page(page)


def gettempdir_for_test():
    return tempfile.gettempdir()


if __name__ == "__main__":
    unittest.main()
