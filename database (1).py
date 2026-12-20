import sqlite3
from pathlib import Path
from contextlib import contextmanager
from config.settings import DB_PATH

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS sources(
 id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, source_type TEXT NOT NULL DEFAULT 'folder',
 last_scan TEXT, status TEXT NOT NULL DEFAULT 'new'
);
CREATE TABLE IF NOT EXISTS documents(
 id INTEGER PRIMARY KEY, source_id INTEGER, path TEXT NOT NULL, display_name TEXT NOT NULL,
 extension TEXT, size INTEGER DEFAULT 0, modified TEXT, sha256 TEXT,
 archive_path TEXT, archive_member TEXT, extracted_text TEXT DEFAULT '',
 indexed_at TEXT, status TEXT DEFAULT 'indexed',
 UNIQUE(path, archive_path, archive_member),
 FOREIGN KEY(source_id) REFERENCES sources(id)
);
CREATE INDEX IF NOT EXISTS idx_documents_name ON documents(display_name);
CREATE INDEX IF NOT EXISTS idx_documents_sha ON documents(sha256);
CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
 display_name, path, extracted_text, content='documents', content_rowid='id'
);
CREATE TRIGGER IF NOT EXISTS documents_ai AFTER INSERT ON documents BEGIN
 INSERT INTO documents_fts(rowid, display_name, path, extracted_text)
 VALUES(new.id, new.display_name, new.path, new.extracted_text);
END;
CREATE TRIGGER IF NOT EXISTS documents_ad AFTER DELETE ON documents BEGIN
 INSERT INTO documents_fts(documents_fts, rowid, display_name, path, extracted_text)
 VALUES('delete', old.id, old.display_name, old.path, old.extracted_text);
END;
CREATE TRIGGER IF NOT EXISTS documents_au AFTER UPDATE ON documents BEGIN
 INSERT INTO documents_fts(documents_fts, rowid, display_name, path, extracted_text)
 VALUES('delete', old.id, old.display_name, old.path, old.extracted_text);
 INSERT INTO documents_fts(rowid, display_name, path, extracted_text)
 VALUES(new.id, new.display_name, new.path, new.extracted_text);
END;
"""

def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


@contextmanager
def session():
    con = connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def add_source(path):
    with session() as con:
        con.execute("INSERT OR IGNORE INTO sources(path) VALUES(?)", (str(path),))
        return con.execute("SELECT id FROM sources WHERE path=?", (str(path),)).fetchone()["id"]

def upsert_document(data):
    with session() as con:
        con.execute("""
        INSERT INTO documents(source_id,path,display_name,extension,size,modified,sha256,
          archive_path,archive_member,extracted_text,indexed_at,status)
        VALUES(:source_id,:path,:display_name,:extension,:size,:modified,:sha256,
          :archive_path,:archive_member,:extracted_text,:indexed_at,:status)
        ON CONFLICT(path,archive_path,archive_member) DO UPDATE SET
          display_name=excluded.display_name, extension=excluded.extension,
          size=excluded.size, modified=excluded.modified, sha256=excluded.sha256,
          extracted_text=excluded.extracted_text, indexed_at=excluded.indexed_at,
          status=excluded.status
        """, data)

def search(query="", extension="", sources=None, include_archives=True):
    """Search indexed documents, optionally restricted to one or more source roots."""
    with session() as con:
        sql = """SELECT d.* FROM documents d"""
        params = []
        if query.strip():
            sql += " JOIN documents_fts f ON f.rowid=d.id"
        sql += " WHERE 1=1"
        if query.strip():
            terms = " ".join('"' + t.replace('"','""') + '"' for t in query.split() if t)
            sql += " AND documents_fts MATCH ?"
            params.append(terms)
        if extension:
            sql += " AND lower(d.extension)=?"
            params.append(extension.lower())
        if not include_archives:
            sql += " AND d.archive_path IS NULL"
        if sources:
            source_clauses = []
            for source in sources:
                source = str(source)
                # Match the root itself or descendants, never similarly-prefixed siblings
                # such as C:/Docs2 when the selected root is C:/Docs.
                source_clauses.append(
                    "(d.path=? OR (substr(d.path,1,length(?))=? AND "
                    "(substr(d.path,length(?)+1,1) IN ('/','\\') OR substr(?,-1,1) IN ('/','\\'))) "
                    "OR COALESCE(d.archive_path,'')=? OR "
                    "(substr(COALESCE(d.archive_path,''),1,length(?))=? AND "
                    "(substr(COALESCE(d.archive_path,''),length(?)+1,1) IN ('/','\\') "
                    "OR substr(?,-1,1) IN ('/','\\'))))"
                )
                params.extend([source, source, source, source, source, source,
                               source, source, source, source])
            sql += " AND (" + " OR ".join(source_clauses) + ")"
        sql += " ORDER BY d.modified DESC LIMIT 5000"
        return con.execute(sql, params).fetchall()

def stats():
    with session() as con:
        count = con.execute("SELECT COUNT(*) n FROM documents").fetchone()["n"]
        sources = con.execute("SELECT COUNT(*) n FROM sources").fetchone()["n"]
        archives = con.execute("SELECT COUNT(*) n FROM documents WHERE archive_path IS NOT NULL").fetchone()["n"]
        return count, sources, archives


def relocate_document(document_id, new_path, new_name, new_size, new_modified):
    with session() as con:
        con.execute("""
            UPDATE documents
            SET path=?, display_name=?, extension=?, size=?, modified=?,
                archive_path=NULL, archive_member=NULL, status='collected'
            WHERE id=?
        """, (str(new_path), new_name, Path(new_name).suffix.lower(),
              int(new_size), new_modified, int(document_id)))


def get_sources():
    with session() as con:
        return con.execute("SELECT id, path, status FROM sources ORDER BY path").fetchall()
