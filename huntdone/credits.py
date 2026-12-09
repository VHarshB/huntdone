"""Transactional sprint ledger, called only inside Store.tx()."""
import time,uuid

def change(c,uid,mid,state,reason):
    row=c.execute('SELECT state FROM credits WHERE match_id=?',(mid,)).fetchone();old=row['state'] if row else None
    if old==state:return
    c.execute('INSERT INTO credits VALUES(?,?,?) ON CONFLICT(match_id) DO UPDATE SET state=excluded.state',(mid,uid,state))
    c.execute('INSERT INTO credit_events VALUES(?,?,?,?,?,?)',(uuid.uuid4().hex,uid,mid,state,reason,time.time()))

def reconcile(c,uid):
    # Reserve/commit on promotion, before new admissions. Do not release merely
    # because a board is temporarily stale or a user dismissed a delivered match.
    rows=c.execute('SELECT m.id,m.state,m.artifact,j.seen,cr.state credit FROM matches m JOIN jobs j ON j.id=m.job LEFT JOIN credits cr ON cr.match_id=m.id WHERE m.uid=?',(uid,)).fetchall()
    replacements=c.execute("SELECT count(*) FROM credit_events WHERE uid=? AND reason='closed replacement'",(uid,)).fetchone()[0]
    for r in rows:
        old=r['credit'];mid=r['id'];state=r['state']
        if old=='released':continue
        if old=='committed':
            if r['seen']==0 and state not in ('applied','dismissed') and replacements<10:
                change(c,uid,mid,'released','closed replacement');replacements+=1
            continue
        if r['artifact'] or state=='applied':change(c,uid,mid,'committed','prepared or promoted')
        elif state in ('failed','stale','dismissed') or r['seen']==0:
            if old=='reserved':change(c,uid,mid,'released','undelivered')
        elif state in ('queued','working','matched'):change(c,uid,mid,'reserved','promoted')

def used(c,uid,exclude=None):
    if exclude:return c.execute("SELECT count(*) FROM credits WHERE uid=? AND state IN ('reserved','committed') AND match_id<>?",(uid,exclude)).fetchone()[0]
    return c.execute("SELECT count(*) FROM credits WHERE uid=? AND state IN ('reserved','committed')",(uid,)).fetchone()[0]
