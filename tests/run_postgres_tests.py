"""Run the legacy end-to-end bot suite against an ephemeral PostgreSQL database.

The original suite predates the Supabase migration. This adapter replaces only
its SQLite-only bootstrap/migration check; all customer/admin flow assertions
run unchanged against PostgreSQL.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEGACY = os.path.join(ROOT, "tests", "run_tests.py")

with open(LEGACY, encoding="utf-8") as f:
    source = f.read()

source = source.replace(
    'import json\nimport os\n',
    'import json\nimport os\nimport psycopg\n',
    1,
)
source = source.replace('    "DB_PATH": os.path.join(TMP, "test.db"),\n', "")
source = source.replace("reminded=0", "reminded=FALSE")
source = source.replace("/login%st=", "/login?t=")
source = source.replace('params = {"order": f"%sid={oid_base}", "user": f"%sid={ur}"}', 'params = {"order": f"?id={oid_base}", "user": f"?id={ur}"}')
source = source.replace(
    'tap(u1, "buy_duration_30")',
    'mark()\ntap(u1, "menu_buy")\ncheck("What would you like to buy?" in txt(last(u1)), "Buy Subscription opens the category menu")\ncheck(any(s["type"] == "answer_cb" for s in B.bot.sent), "Buy Subscription callback is acknowledged")\ntap(u1, "buy_duration_30")',
    1,
)

# Create the same PostgreSQL schema used in production before running flows.
anchor = "db.init_db()\ndb.set_setting(\"hours_enabled\", \"0\")"
bootstrap = """with psycopg.connect(os.environ["DATABASE_URL"]) as schema_conn:
    migration = open(os.path.join(ROOT, "supabase", "migrations", "20261221_initial_gvpn_schema.sql"), encoding="utf-8").read()
    for statement in migration.split(";"):
        if statement.strip():
            schema_conn.execute(statement)

db.init_db()
db.set_setting("hours_enabled", "0")"""
if anchor not in source:
    raise SystemExit("Could not locate test database bootstrap")
source = source.replace(anchor, bootstrap, 1)

# Exercise the scheduled-backup decision and a real PostgreSQL backup archive.
backup_checks = """
# Repeated plan sync regression: Supavisor transaction pooling must not
# reuse named prepared statements across backend connections.
_active = db.get_active_plans()
_sync_payload = [
    {"duration_days": int(p["duration_days"]), "traffic_gb": p["traffic_gb"], "price": int(p["price"])}
    for p in _active
]
_sync_payload.append({"duration_days": 9999, "traffic_gb": 9999, "price": 1})
_sync_count_1 = db.sync_plans(_sync_payload)
_sync_count_2 = db.sync_plans(_sync_payload)
check(_sync_count_1 == _sync_count_2 == len(_sync_payload), "repeated plan sync works without prepared-statement collisions")
with db.get_conn() as _cleanup_conn:
    _cleanup_conn.execute("DELETE FROM plans WHERE duration_days=9999 AND traffic_gb=9999")

# Backup regression checks
check(backup_mod.backup_due(B.datetime(2026, 1, 1, 3, 0), 3, None), "automatic backup becomes due at 03:00")
check(not backup_mod.backup_due(B.datetime(2026, 1, 1, 2, 59), 3, None), "automatic backup is not early")
check(not backup_mod.backup_due(B.datetime(2026, 1, 1, 3, 0), 3, "2026-01-01"), "automatic backup runs only once per day")
backup_path = backup_mod.make_backup_zip(os.environ["DATABASE_URL"])
with zipfile.ZipFile(backup_path) as archive:
    names = archive.namelist()
    payload = archive.read(names[0]).decode("utf-8") if names else ""
    check(len(names) == 1 and names[0].endswith(".sql"), "PostgreSQL backup creates one SQL archive")
    check("-- TABLE: users" in payload and "INSERT INTO \\"users\\"" in payload, "PostgreSQL backup contains user data")
os.remove(backup_path)
os.rmdir(os.path.dirname(backup_path))

"""
# The old SQLite migration test is no longer relevant after the PostgreSQL cutover.
start = source.index('# =================================================================== 11')
end = source.index('# =================================================================== result', start)
pg_checks = """# =================================================================== 11
section("10. PostgreSQL schema, locales, keyboards")
with db.get_conn() as conn:
    present = {r["table_name"] for r in conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
    ).fetchall()}
required = {"users", "plans", "orders", "subscriptions", "settings", "bans", "discounts", "refunds"}
check(required <= present, f"production PostgreSQL schema is complete -> {sorted(required - present) or 'ok'}")
check(db.get_stats()["total_orders"] >= 0, "PostgreSQL aggregate queries execute")

"""
source = source[:start] + pg_checks + source[end:]

result_marker = "# =================================================================== result"
if result_marker not in source:
    raise SystemExit("Could not locate test result section")
source = source.replace(result_marker, backup_checks + result_marker, 1)

exec(compile(source, LEGACY, "exec"), {"__file__": LEGACY, "__name__": "__main__"})
