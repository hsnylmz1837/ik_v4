from datetime import date
from io import StringIO
import csv
from core import check_open, hours, minute


def import_terminal(data, state, company, clock):
    """Import complete terminal intervals only. Existing raw days can never be replaced."""
    parsed = csv.DictReader(StringIO(data.decode("utf-8-sig")))
    if parsed.fieldnames != ["sicil", "tarih", "giris", "cikis", "terminal"]:
        raise ValueError("CSV başlığı örnekle aynı olmalı.")
    grouped = {}
    for row in parsed:
        if None in row or any(
            not isinstance(v, str) or not v.strip() for v in row.values()
        ):
            raise ValueError("CSV satırı eksik veya fazladan alan içeriyor.")
        e = row["sicil"]
        p = state["person"].get(e)
        if not p or p["company"] != company:
            raise ValueError("Şirket kapsamı dışında sicil.")
        d = date.fromisoformat(row["tarih"])
        if d > clock:
            raise ValueError("Gelecek tarihli ham hareket.")
        a, b = row["giris"], row["cikis"]
        minute(a)
        minute(b)
        if not row["terminal"].strip():
            raise ValueError("Terminal adı gerekli.")
        key = e + "/" + str(d)
        val = grouped.setdefault(key, dict(pairs=[], source=row["terminal"]))
        if val["source"] != row["terminal"]:
            raise ValueError("Bir gün için aynı kaynak adı beklenir.")
        if [a, b] not in val["pairs"]:
            val["pairs"].append([a, b])
    changes = []
    for key, v in grouped.items():
        hours(v["pairs"])
        old = state["raw"].get(key)
        if old == v:
            continue
        if old:
            raise ValueError(
                f"{key} için ham kayıt zaten var. Düzeltme akışını kullanın."
            )
        check_open(state, company, [key.split("/")[1]])
        changes.append(("raw", key, v))
    return changes
