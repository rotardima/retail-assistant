"""Authoritative document registry and local demo state."""
from contextlib import contextmanager
from datetime import date
import os, sqlite3
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = Path(os.getenv("RETAIL_DATA", BASE / "data"))
DATA.mkdir(exist_ok=True, parents=True)
DSN = os.getenv("RETAIL_POSTGRES")
ROLES = {"dataset":"Весь датасет","director":"Директор магазина", "admin":"Администратор", "cashier":"Кассир", "editor":"Методолог"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
 id TEXT PRIMARY KEY, title TEXT NOT NULL, filename TEXT NOT NULL, family TEXT NOT NULL,
 edition TEXT NOT NULL, starts TEXT NOT NULL, expires TEXT NOT NULL, status TEXT NOT NULL,
 access_list TEXT NOT NULL, topic TEXT NOT NULL, owner TEXT NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sections(
 doc TEXT NOT NULL REFERENCES docs(id), num INTEGER NOT NULL, heading TEXT NOT NULL, content TEXT NOT NULL,
 PRIMARY KEY (doc,num)
);
CREATE TABLE IF NOT EXISTS dataset_docs(
 doc TEXT PRIMARY KEY REFERENCES docs(id)
);
CREATE TABLE IF NOT EXISTS sessions(
 sid TEXT PRIMARY KEY, profile TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events(
 id TEXT PRIMARY KEY, sid TEXT NOT NULL, thread TEXT NOT NULL, profile TEXT NOT NULL, created REAL NOT NULL,
 query TEXT NOT NULL, result TEXT NOT NULL, mode TEXT NOT NULL, ms INTEGER NOT NULL,
 feedback TEXT NOT NULL DEFAULT '', ticket TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS threads ON events(sid,thread,created);
CREATE TABLE IF NOT EXISTS journal(
 id TEXT PRIMARY KEY, created REAL NOT NULL, doc TEXT NOT NULL, action TEXT NOT NULL, profile TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS versions(k TEXT PRIMARY KEY, v INTEGER NOT NULL);
INSERT INTO versions VALUES('catalog',1) ON CONFLICT DO NOTHING
"""

class Connection:
    def __init__(self, db):
        self.db = db

    def execute(self, sql, args=()):
        return self.db.execute(sql.replace('?', '%s') if DSN else sql, args)

    def many(self,sql,rows):
        with_cursor = self.db.cursor()
        with_cursor.executemany(sql.replace('?', '%s') if DSN else sql, rows)
        with_cursor.close()

@contextmanager
def db():
    if DSN:
        import psycopg
        from psycopg.rows import dict_row
        conn = psycopg.connect(DSN, row_factory=dict_row)
    else:
        conn = sqlite3.connect(DATA / "retail.db", timeout=20)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield Connection(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init():
    with db() as c:
        for query in SCHEMA.split(';'):
            if query.strip():
                c.execute(query)

def stamp(c):
    return str(date.today())+":"+str(c.execute("SELECT v FROM versions WHERE k='catalog'").fetchone()["v"])

def bump(c):
    c.execute("UPDATE versions SET v=v+1 WHERE k='catalog'")

FIELDS="id,title,filename,family,edition,starts,expires,status,access_list,topic,owner"
INDEX_SQL="""SELECT d.id AS doc,d.title,s.num,s.heading,s.content FROM docs d
 JOIN sections s ON d.id=s.doc LEFT JOIN dataset_docs a ON d.id=a.doc
 WHERE s.content<>'' AND (a.doc IS NOT NULL OR
 (d.status='live' AND d.owner<>'' AND d.starts<>'' AND d.access_list<>''))
 ORDER BY d.id,s.num"""

def published(row, today=None):
    today = today or date.today().isoformat()
    return bool(row and row['status']=='live' and row['starts'] and row['starts']<=today
                and (not row['expires'] or today<row['expires']) and row['owner']
                and row['access_list'])

def active(row,role,today=None):
    return published(row,today) and role in row['access_list'].split(',')

def readable(c,row,role):
    if not row:return False
    if role=="dataset":
        return c.execute("SELECT doc FROM dataset_docs WHERE doc=?",(row['id'],)).fetchone() is not None
    return active(row,role)

def available(c, role):
    if role=="dataset":
        rows=c.execute("SELECT "+FIELDS+" FROM docs WHERE id IN (SELECT doc FROM dataset_docs)").fetchall()
        return {r['id']:dict(r) for r in rows}
    today=date.today().isoformat()
    rows=c.execute("SELECT "+FIELDS+" FROM docs WHERE status='live' AND starts<>'' AND starts<=? "
                   "AND (expires='' OR expires>?) AND owner<>'' AND (','||access_list||',') LIKE ?",
                   (today,today,'%,'+role+',%')).fetchall()
    return {r['id']:dict(r) for r in rows}

def verify(c, role, refs):
    # Re-read the live registry independently from the search snapshot, including section identity.
    for ref in refs:
        r=c.execute("SELECT d.* FROM docs d JOIN sections s ON d.id=s.doc WHERE d.id=? AND s.num=?",
                    (ref["doc"],ref["num"])).fetchone()
        if not readable(c,r,role):
            return False
    return True
