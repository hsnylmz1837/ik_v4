"""SQLite bireysel deneme, PostgreSQL oturumlar arası kalıcı pilot."""

from contextlib import closing
from tempfile import TemporaryDirectory
from pathlib import Path
import json
import core


def postgres(path):
    return str(path).startswith(("postgresql://", "postgres://"))


def connect(path):
    if not postgres(path):
        return core.connect(path)
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(path, row_factory=dict_row)


def init(path):
    if not postgres(path):
        return core.init(path)
    with connect(path) as db:
        db.execute("SELECT pg_advisory_xact_lock(70495122)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS journal(seq BIGSERIAL PRIMARY KEY, ts TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP, actor TEXT, action TEXT, grp TEXT, item TEXT, payload TEXT)"
        )
        if db.execute("SELECT 1 FROM journal LIMIT 1").fetchone():
            return
        db.execute("""CREATE OR REPLACE FUNCTION ik_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'Eklemeli işlem geçmişi'; END; $$""")
        db.execute(
            "CREATE TRIGGER ik_history BEFORE UPDATE OR DELETE OR TRUNCATE ON journal FOR EACH STATEMENT EXECUTE FUNCTION ik_append_only()"
        )
        with TemporaryDirectory() as td:
            seed = Path(td) / "seed.sqlite"
            core.init(seed)
            with closing(core.connect(seed)) as src:
                rows = [
                    tuple(r)
                    for r in src.execute(
                        "SELECT actor,action,grp,item,payload FROM journal ORDER BY seq"
                    )
                ]
            with db.cursor() as cur:
                cur.executemany(
                    "INSERT INTO journal(actor,action,grp,item,payload) VALUES(%s,%s,%s,%s,%s)",
                    rows,
                )


def read(path):
    if not postgres(path):
        return core.read(path)
    s = {g: {} for g in core.GROUPS}
    with connect(path) as db:
        # One repeatable snapshot for the ledger version and the projection.
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        r = db.execute("SELECT MAX(seq) AS revision FROM journal").fetchone()
        rows = db.execute(
            "SELECT DISTINCT ON(grp,item) grp,item,payload,seq FROM journal ORDER BY grp,item,seq DESC"
        ).fetchall()
    for row in sorted(rows, key=lambda x: x["seq"]):
        s[row["grp"]][row["item"]] = json.loads(row["payload"])
    return s, r["revision"]


def commit(path, rev, actor, action, changes):
    if not postgres(path):
        return core.commit(path, rev, actor, action, changes)
    with connect(path) as db:
        db.execute("SELECT pg_advisory_xact_lock(70495122)")
        if (
            db.execute("SELECT MAX(seq) AS revision FROM journal").fetchone()[
                "revision"
            ]
            != rev
        ):
            raise ValueError("Başka bir işlem kaydedildi. Sayfayı yenileyin.")
        for g, k, v in changes:
            db.execute(
                "INSERT INTO journal(actor,action,grp,item,payload) VALUES(%s,%s,%s,%s,%s)",
                (actor, action, g, k, json.dumps(v, ensure_ascii=False)),
            )


def legacy_balances(path, key, emp):
    """Replay the ledger up to first request and first actual use for older documents."""
    state = {g: {} for g in core.GROUPS}
    result = {}
    with closing(connect(path)) as db:
        rows = db.execute(
            "SELECT grp,item,payload FROM journal WHERE grp IN ('person','leave','accrual') ORDER BY seq"
        )
        for row in rows:
            g, k = row["grp"], row["item"]
            v = json.loads(row["payload"])
            if (k if g == "person" else v.get("emp")) != emp:
                continue
            if g == "leave" and k == key and emp in state["person"]:
                before = core.balance(state, emp)
                result.setdefault(
                    "plan_balance", core.balance_fields(before, v["plan"], v["kind"])
                )
                if v["status"] == "Kullanıldı":
                    result.setdefault(
                        "actual_balance",
                        core.balance_fields(before, v["actual"], v["kind"]),
                    )
                    break
            state[g][k] = v
    return result
