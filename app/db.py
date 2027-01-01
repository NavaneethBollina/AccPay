"""Storage. One SQLite file holds every record as JSON, plus a sealed activity log. A copy is kept in memory so screens are quick."""
import hashlib, json, sqlite3
from . import config

VERSION = 7        # raise this when the records change shape; old demo data is then cleared
KINDS = ("order", "vendor", "receipt", "stray", "loose", "list", "mail", "meta")
load = lambda name: json.loads((config.DATA / name).read_text(encoding="utf-8"))
COMPANY, STAFF = load("company.json"), load("staff.json")
memory = {k: {} for k in KINDS}         # kind -> id -> record

def connect():
    config.RUNTIME.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(config.RUNTIME / "app.db", timeout=30); c.row_factory = sqlite3.Row
    return c

def setup():
    """Opens the storage. Returns True if it is empty and needs the demo records."""
    with connect() as c:
        if c.execute("PRAGMA user_version").fetchone()[0] != VERSION:
            for t in [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]: c.execute(f'DROP TABLE "{t}"')
            c.execute(f"PRAGMA user_version = {VERSION}")
        c.execute("CREATE TABLE IF NOT EXISTS record (kind TEXT, id TEXT, body TEXT, PRIMARY KEY (kind, id))")
        c.execute("CREATE TABLE IF NOT EXISTS seen (id TEXT PRIMARY KEY)")
        c.execute("CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, who TEXT, what TEXT, detail TEXT, ref TEXT, seal TEXT)")
        rows = c.execute("SELECT * FROM record").fetchall()
    for k in KINDS: memory[k].clear()
    for r in rows: memory[r["kind"]][r["id"]] = json.loads(r["body"])
    return not rows

def write(changes, entries):
    """Saves every change of one action, and its log entries, together or not at all. A record set to None is removed."""
    bodies = {k: None if v is None else json.dumps(v, ensure_ascii=False) for k, v in changes.items()}
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        for (kind, i), body in bodies.items():
            if body is None: c.execute("DELETE FROM record WHERE kind=? AND id=?", (kind, i))
            else: c.execute("INSERT OR REPLACE INTO record VALUES (?,?,?)", (kind, i, body))
        last = c.execute("SELECT seal FROM audit ORDER BY id DESC LIMIT 1").fetchone(); seal = last["seal"] if last else ""
        for e in entries:
            row = (e["at"], e["who"], e["what"], e["detail"], json.dumps(e["ref"])); seal = _seal(seal, *row)
            c.execute("INSERT INTO audit (at, who, what, detail, ref, seal) VALUES (?,?,?,?,?,?)", (*row, seal))
    for (kind, i), body in bodies.items():
        if body is None: memory[kind].pop(i, None)
        else: memory[kind][i] = json.loads(body)

def clear():
    """Clears every record for a fresh demo. The activity log and the list of emails already handled are kept."""
    with connect() as c: c.execute("DELETE FROM record")
    for k in KINDS: memory[k].clear()
    for p in (config.RUNTIME / "files").glob("*.pdf"): p.unlink()

# --- emails already handled ---
def first_time(i):
    with connect() as c: return c.execute("INSERT OR IGNORE INTO seen VALUES (?)", (i,)).rowcount == 1

# --- activity log: each entry's seal covers the one before it, so editing or removing an old entry shows ---
def _seal(before, *row): return hashlib.sha256(json.dumps([before, *row]).encode()).hexdigest()
def log(limit=400):
    with connect() as c: return [{**{k: r[k] for k in ("at", "who", "what", "detail")}, "ref": json.loads(r["ref"])} for r in c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))]
def log_is_whole():
    before = ""
    with connect() as c:
        for n, r in enumerate(c.execute("SELECT * FROM audit ORDER BY id"), 1):
            if r["id"] != n or r["seal"] != _seal(before, r["at"], r["who"], r["what"], r["detail"], r["ref"]): return False
            before = r["seal"]
    return True
