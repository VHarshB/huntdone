"""Explicit PostgreSQL backend; SQLite remains local-only. One transactional lock
preserves the prototype's serialization invariant across web/worker processes.
A future scale-out migration can replace it with per-tenant locks.
"""
import re

class Row(dict):
    def __getitem__(self,key):
        return list(self.values())[key] if isinstance(key,int) else super().__getitem__(key)

class Postgres:
    def __init__(self,dsn):
        import psycopg
        from psycopg.rows import dict_row
        self.raw=psycopg.connect(dsn,connect_timeout=10,row_factory=dict_row,prepare_threshold=None)
        self.raw.execute('SELECT pg_advisory_xact_lock(72163481)')
    def execute(self,sql,params=()):
        sql=sql.replace('?','%s')
        if re.match(r'INSERT OR IGNORE INTO ',sql,re.I):
            sql=re.sub(r'INSERT OR IGNORE INTO ','INSERT INTO ',sql,flags=re.I)+' ON CONFLICT DO NOTHING'
        return Cursor(self.raw.execute(sql,params))
    def executescript(self,sql):
        for stmt in sql.split(';'):
            if stmt.strip(): self.execute(re.sub(r'\bREAL\b','DOUBLE PRECISION',stmt))
    def commit(self):self.raw.commit()
    def rollback(self):self.raw.rollback()
    def close(self):self.raw.close()
class Cursor:
    def __init__(self,cur):self.cur=cur
    @property
    def rowcount(self):return self.cur.rowcount
    def fetchone(self):
        row=self.cur.fetchone();return Row(row) if row is not None else None
    def fetchall(self):return [Row(r) for r in self.cur.fetchall()]
    def __iter__(self):return (Row(r) for r in self.cur)
