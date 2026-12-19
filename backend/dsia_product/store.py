"""Durable project, run, cache and usage storage."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import sqlite3
import uuid

def now():
    return datetime.now(timezone.utc).isoformat()

def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

class Store:
    def __init__(self, directory: Path):
        self.directory=directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path=self.directory/"dsia.sqlite"
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, project TEXT NOT NULL, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS results(run_id TEXT, item_id TEXT, data TEXT NOT NULL, PRIMARY KEY(run_id,item_id));
                CREATE TABLE IF NOT EXISTS cache(project TEXT, fingerprint TEXT, data TEXT NOT NULL, PRIMARY KEY(project,fingerprint));
                CREATE TABLE IF NOT EXISTS usage(project TEXT, id TEXT PRIMARY KEY, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS discoveries(project TEXT, fingerprint TEXT, data TEXT NOT NULL, PRIMARY KEY(project,fingerprint));
            """)
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=30)
        try:
            yield db
            db.commit()
        finally:
            db.close()
    def create(self, payload):
        item={"id":uuid.uuid4().hex,"created_at":now(),**payload}
        with self.connect() as db:db.execute("INSERT INTO projects VALUES(?,?)",(item["id"],encode(item)))
        return item
    def project(self, ident):
        with self.connect() as db:row=db.execute("SELECT data FROM projects WHERE id=?",(ident,)).fetchone()
        if not row:raise KeyError("Project not found")
        return json.loads(row[0])
    def projects(self):
        with self.connect() as db:rows=db.execute("SELECT data FROM projects ORDER BY rowid DESC").fetchall()
        return [json.loads(r[0]) for r in rows]
    def update_project(self, ident, changes):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT data FROM projects WHERE id=?",(ident,)).fetchone()
            if not row:raise KeyError("Project not found")
            item=json.loads(row[0]);item.update(changes)
            db.execute("UPDATE projects SET data=? WHERE id=?",(encode(item),ident))
        return item
    def create_run(self, project, mode, fingerprint, total=0):
        item={"id":uuid.uuid4().hex,"project_id":project,"mode":mode,"fingerprint":fingerprint,"status":"queued","phase":"Queued","progress":0,"total":total,"cached":0,"cancel_requested":False,"created_at":now(),"error":None}
        with self.connect() as db:db.execute("INSERT INTO runs VALUES(?,?,?)",(item["id"],project,encode(item)))
        return item
    def run(self, ident):
        with self.connect() as db:row=db.execute("SELECT data FROM runs WHERE id=?",(ident,)).fetchone()
        if not row:raise KeyError("Run not found")
        return json.loads(row[0])
    def runs(self, project):
        with self.connect() as db:rows=db.execute("SELECT data FROM runs WHERE project=? ORDER BY rowid DESC",(project,)).fetchall()
        return [json.loads(r[0]) for r in rows]
    def update_run(self, ident, **changes):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT data FROM runs WHERE id=?",(ident,)).fetchone()
            item=json.loads(row[0]);item.update(changes)
            db.execute("UPDATE runs SET data=? WHERE id=?",(encode(item),ident))
        return item
    def recover(self):
        with self.connect() as db:
            for ident,raw in db.execute("SELECT id,data FROM runs").fetchall():
                item=json.loads(raw)
                if item["status"] in {"running","queued"}:
                    item.update(status="interrupted",phase="Interrupted; restart to reuse completed work")
                    db.execute("UPDATE runs SET data=? WHERE id=?",(encode(item),ident))
    def save_result(self, run, item):
        with self.connect() as db:db.execute("INSERT OR REPLACE INTO results VALUES(?,?,?)",(run,item["id"],encode(item)))
    def results(self, run):
        with self.connect() as db:rows=db.execute("SELECT data FROM results WHERE run_id=? ORDER BY rowid",(run,)).fetchall()
        return [json.loads(r[0]) for r in rows]
    def cached(self, project, key):
        with self.connect() as db:row=db.execute("SELECT data FROM cache WHERE project=? AND fingerprint=?",(project,key)).fetchone()
        return json.loads(row[0]) if row else None
    def save_cache(self, project, key, item):
        with self.connect() as db:db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?)",(project,key,encode(item)))
    def record_usage(self, project, item):
        with self.connect() as db:db.execute("INSERT INTO usage VALUES(?,?,?)",(project,uuid.uuid4().hex,encode({"time":now(),**item})))
    def usage(self, project):
        with self.connect() as db:rows=db.execute("SELECT data FROM usage WHERE project=? ORDER BY rowid",(project,)).fetchall()
        return [json.loads(r[0]) for r in rows]
    def discovery(self, project, key):
        with self.connect() as db:row=db.execute("SELECT data FROM discoveries WHERE project=? AND fingerprint=?",(project,key)).fetchone()
        return json.loads(row[0]) if row else None
    def save_discovery(self, project,key,item):
        with self.connect() as db:db.execute("INSERT OR REPLACE INTO discoveries VALUES(?,?,?)",(project,key,encode(item)))
