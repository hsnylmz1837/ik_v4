from io import BytesIO
from pathlib import Path
from html import escape
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


def fields(key, l, p, actual):
    amounts = l["actual"] if actual else l["plan"]
    snapshot = l.get("actual_balance" if actual else "plan_balance", {})

    def amount(k):
        return f"{snapshot[k]:g} gün" if k in snapshot else "Kayıt bulunamadı"

    return [
        ("Belge no", key + ("/K" if actual else "/T")),
        ("İşveren", p["company"]),
        (
            "Düzenleme tarihi",
            l.get(
                "confirmed_date" if actual else "request_date",
                l["end"] if actual else l["start"],
            ),
        ),
        ("Personel", p["name"] + " · " + l["emp"]),
        ("Birim", p["dept"]),
        ("Tür", l["kind"]),
        ("Talep edilen dönem", l["start"] + " — " + l["end"]),
        ("Gün bölümü", l["part"]),
        (
            "Saat aralığı",
            {
                "Tam gün": "Vardiya planına göre",
                "Sabah": "07.30–13.00",
                "Öğleden sonra": "13.00–17.30",
            }[l["part"]],
        ),
        ("Ücretsiz yol izni talebi", "Var" if l["road"] else "Yok"),
        (
            "Fiilen kullanılan tarihler" if actual else "Planlanan tarihler",
            ", ".join(f"{d} ({u:g})" for d, u in sorted(amounts.items())),
        ),
        ("Toplam gün", str(sum(amounts.values()))),
        ("Önceki yıllık izin bakiyesi", amount("before")),
        (
            "Kullanılan yıllık izin" if actual else "Kullanılacak yıllık izin",
            amount("debit"),
        ),
        (
            "Kalan yıllık izin bakiyesi" if actual else "Planlanan kalan bakiye",
            amount("after"),
        ),
        ("Açıklama", l.get("reason", "")),
        (
            "Çalışan beyanı",
            "Yukarıdaki fiilî kullanım bilgilerimi kontrol ettim."
            if actual
            else "Belirtilen tarihler için talebimi sunarım.",
        ),
    ]


def pdf(title, rows):
    font = "DemoSans"
    pdfmetrics.registerFont(
        TTFont(font, str(Path(__file__).parent / "assets/DejaVuSans.ttf"))
    )
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, title=title)
    style = ParagraphStyle("body", fontName=font, fontSize=10, leading=15)

    def para(t):
        return Paragraph(escape(str(t)), style)

    table = Table([[para(k), para(v)] for k, v in rows], colWidths=[140, 330])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                (
                    "ROWBACKGROUNDS",
                    (0, 0),
                    (-1, -1),
                    [colors.white, colors.HexColor("#eff4f4")],
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    doc.build(
        [
            para("ÖRNEK PERSONEL BELGESİ"),
            Spacer(1, 12),
            Paragraph(
                title, ParagraphStyle("heading", fontName=font, fontSize=18, leading=24)
            ),
            Spacer(1, 12),
            table,
            Spacer(1, 35),
            para(
                "Çalışan / Tarih / İmza                         Yetkili amir / Tarih / İmza"
            ),
        ]
    )
    return out.getvalue()


def print_html(title, rows):
    content = "".join(
        f"<tr><th>{escape(str(k))}</th><td>{escape(str(v))}</td></tr>" for k, v in rows
    )
    return (
        """<meta charset="UTF-8"><style>body{font:15px system-ui;background:#15252c;color:#fff;padding:12px}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:6px;border-bottom:1px solid #ccc}th{width:32%}button{padding:8px 16px} @media print{body,th,td{background:white;color:black}button{display:none}}</style>"""
        + f"<button onclick='window.print()'>Yazdır / PDF olarak kaydet</button><h2>{escape(title)}</h2><p>Örnek personel belgesi</p><table>{content}</table><p>Çalışan / Tarih / İmza　　　　　　　　 Yetkili amir / Tarih / İmza</p>"
    )


def excel(sheets):
    wb = Workbook()
    wb.remove(wb.active)
    for title, records in sheets.items():
        ws = wb.create_sheet(title)
        if not records:
            ws.append(["Kayıt bulunmuyor"])
            continue
        cols = list(records[0])
        ws.append(cols)
        for idx, row in enumerate(records, 2):
            for col, k in enumerate(cols, 1):
                value = row.get(k)
                cell = ws.cell(idx, col, value)
                if isinstance(value, str):
                    cell.data_type = "s"
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
        for i, c in enumerate(ws[1], 1):
            c.font = Font(color="FFFFFF", bold=True)
            c.fill = PatternFill("solid", fgColor="15575C")
            ws.column_dimensions[get_column_letter(i)].width = 22 if i < 8 else 16
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
