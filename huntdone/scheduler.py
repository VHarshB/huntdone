"""Restart-safe periodic ingestion and sprint delivery. Separate worker in production."""
import os,time,logging
from .catalog import approved_boards,fetch_board
from .security import send_mail

def claim(store,name,interval):
    now=time.time()
    with store.tx() as c:
        row=c.execute('SELECT started FROM scheduler_runs WHERE name=?',(name,)).fetchone()
        if row and now-row['started']<interval:return False
        c.execute('INSERT INTO scheduler_runs VALUES(?,?) ON CONFLICT(name) DO UPDATE SET started=excluded.started',(name,now));return True

def tick(store):
    now=time.time()
    if os.getenv('HD_DEMO','1')=='0' and claim(store,'ingestion',3600):
        for board in approved_boards():
            try:store.refresh_board(board,fetch_board(board))
            except Exception:logging.warning('Approved board refresh failed; existing data retained')
    if not claim(store,'delivery',60):return
    with store.tx() as c:
        c.execute("""UPDATE sprints SET state='expired' WHERE state='active' AND "end"<=?""",(now,))
        for table,col in [('sessions','expires'),('auth_tokens','expires'),('rate_limits','window')]:
            c.execute(f'DELETE FROM {table} WHERE "{col}"<?',(now-86400,))
        sprints=c.execute("""SELECT * FROM sprints WHERE state='active' AND mode IN ('paid','test') AND "end">?""",(now,)).fetchall()
    for s in sprints:
        try:
            uid=s['uid'];day=min(15,int((now-s['start'])//86400)+1)
            state=store.state(uid)
            for m in state['matches']:
                if m['state']=='matched':
                    try:store.enqueue(uid,m['id'])
                    except ValueError:pass
            store.discover(uid,10)
            # Daily digest after at least one ready PDF, and once per sprint day.
            if os.getenv('HD_EMAIL_DIGESTS','0')=='1':
                with store.tx() as c:
                    ready=c.execute("SELECT count(*) FROM matches WHERE uid=? AND state='ready' AND updated>=?",(uid,s['start']+(day-1)*86400)).fetchone()[0]
                    u=c.execute('SELECT email FROM users WHERE id=?',(uid,)).fetchone()
                    if not ready or not u:continue
                    # At-most-once send attempt: avoids duplicate mail after ambiguous SMTP failure.
                    won=c.execute('INSERT OR IGNORE INTO deliveries VALUES(?,?,?,?)',(uid,day,'sending',now)).rowcount
                if won:
                    try:send_mail(u['email'],'Your HuntDone matches are ready','Your latest personalized matches are ready. Sign in at '+os.environ['HD_ORIGIN']+' to review them.');status='sent'
                    except Exception:status='failed';logging.warning('Digest delivery failed')
                    with store.tx() as c:c.execute('UPDATE deliveries SET state=? WHERE uid=? AND day=?',(status,uid,day))
        except Exception:logging.warning('Sprint delivery failed; will retry on next tick')
