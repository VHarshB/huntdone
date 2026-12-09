import os,sqlite3,json,time,uuid,hashlib,secrets,contextlib
from pathlib import Path
from .catalog import rank,example_jobs,digest
from .resume import parse_profile,SAMPLE,ai_select,render_pdf,filename
from . import credits

class Store:
    def __init__(self,root):
        self.dsn=os.getenv('HD_DATABASE_URL','');self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True);self.db=self.root/'huntdone.sqlite3'
        with self.tx() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password TEXT,created REAL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid TEXT,expires REAL);
CREATE TABLE IF NOT EXISTS profiles(uid TEXT PRIMARY KEY,version INTEGER,data TEXT);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,data TEXT,version TEXT,seen REAL);
CREATE TABLE IF NOT EXISTS sprints(uid TEXT PRIMARY KEY,"start" REAL,"end" REAL,state TEXT,mode TEXT);
CREATE TABLE IF NOT EXISTS matches(id TEXT PRIMARY KEY,uid TEXT,job TEXT,version TEXT,profile_version INTEGER,state TEXT,fit TEXT,created REAL,updated REAL,artifact TEXT,error TEXT,revision INTEGER DEFAULT 0,UNIQUE(uid,job));
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,match_id TEXT,uid TEXT,state TEXT,created REAL,lease REAL,attempt INTEGER DEFAULT 0,feedback TEXT,revision INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS applications(uid TEXT,match_id TEXT PRIMARY KEY,applied REAL,status TEXT);
CREATE TABLE IF NOT EXISTS ai_calls(id TEXT PRIMARY KEY,uid TEXT,created REAL);
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,uid TEXT,state TEXT,created REAL,session_id TEXT UNIQUE,intent_id TEXT UNIQUE);
CREATE UNIQUE INDEX IF NOT EXISTS order_pending ON orders(uid) WHERE state='pending';
CREATE TABLE IF NOT EXISTS payment_events(id TEXT PRIMARY KEY,kind TEXT,created REAL);
CREATE TABLE IF NOT EXISTS auth_tokens(token TEXT PRIMARY KEY,uid TEXT,kind TEXT,expires REAL);
CREATE TABLE IF NOT EXISTS verified_users(uid TEXT PRIMARY KEY,verified REAL);
CREATE TABLE IF NOT EXISTS rate_limits(key TEXT PRIMARY KEY,"window" REAL,hits INTEGER);
CREATE TABLE IF NOT EXISTS scheduler_runs(name TEXT PRIMARY KEY,started REAL);
CREATE TABLE IF NOT EXISTS deliveries(uid TEXT,day INTEGER,state TEXT,created REAL,PRIMARY KEY(uid,day));
CREATE TABLE IF NOT EXISTS credits(match_id TEXT PRIMARY KEY,uid TEXT,state TEXT);
CREATE TABLE IF NOT EXISTS credit_events(id TEXT PRIMARY KEY,uid TEXT,match_id TEXT,state TEXT,reason TEXT,created REAL);
CREATE INDEX IF NOT EXISTS credits_user ON credits(uid,state);
CREATE INDEX IF NOT EXISTS tasks_queue ON tasks(state,created);
CREATE INDEX IF NOT EXISTS matches_user ON matches(uid,state);
''')
    @contextlib.contextmanager
    def tx(self):
        if self.dsn:
            from .db import Postgres
            c=Postgres(self.dsn)
        else:
            c=sqlite3.connect(self.db,timeout=15);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA journal_mode=WAL');c.execute('BEGIN IMMEDIATE')
        try: yield c;c.commit()
        except: c.rollback();raise
        finally:c.close()
    def create_user(self,email,password):
        if len(password)<10 or len(password)>256 or '@' not in email or len(email)>254: raise ValueError('Use a valid email and a password of at least 10 characters')
        salt=secrets.token_hex(16); encoded=salt+':'+hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex();uid=uuid.uuid4().hex
        with self.tx() as c:
            if not c.execute('INSERT OR IGNORE INTO users VALUES(?,?,?,?)',(uid,email.lower().strip(),encoded,time.time())).rowcount:raise ValueError('Account already exists')
        return uid
    def login(self,email,password):
        with self.tx() as c:r=c.execute('SELECT * FROM users WHERE email=?',(email.lower().strip(),)).fetchone()
        salt=(r['password'].split(':')[0] if r else '00'*16);candidate=salt+':'+hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
        if not r or not secrets.compare_digest(candidate,r['password']):raise ValueError('Invalid email or password')
        return r['id']
    def session(self,uid):
        token=secrets.token_urlsafe(32)
        with self.tx() as c:c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),uid,time.time()+7*86400))
        return token
    def uid(self,token):
        with self.tx() as c:r=c.execute('SELECT uid FROM sessions WHERE token=? AND expires>?',(digest(token or ''),time.time())).fetchone()
        return r['uid'] if r else None
    def seed(self):
        with self.tx() as c:
            for j in example_jobs(): self.upsert(c,j)
    def upsert(self,c,j):
        version=digest(json.dumps(j,sort_keys=True));c.execute('INSERT INTO jobs VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data,version=excluded.version,seen=excluded.seen',(j['id'],json.dumps(j),version,time.time()))
    def refresh_board(self,board,jobs):
        """Reconcile only a successful complete snapshot; retain historical rows."""
        prefix=board['provider']+':'+board['slug']+':'
        incoming={j['id'] for j in jobs}
        if len(incoming)!=len(jobs) or any(not j['id'].startswith(prefix) or j.get('demo') for j in jobs):
            raise ValueError('Invalid snapshot identity')
        with self.tx() as c:
            for j in jobs:self.upsert(c,j)
            for row in c.execute('SELECT id FROM jobs WHERE substr(id,1,?)=? AND seen>0',(len(prefix),prefix)).fetchall():
                if row['id'] not in incoming:
                    c.execute('UPDATE jobs SET seen=0 WHERE id=?',(row['id'],))
    def save_profile(self,uid,text,prefs):
        p=parse_profile(text);p['preferences']=prefs
        with self.tx() as c:
            old=c.execute('SELECT version,data FROM profiles WHERE uid=?',(uid,)).fetchone()
            if old and json.loads(old['data'])==p:return p
            v=(old['version']+1 if old else 1);c.execute('INSERT INTO profiles VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET version=excluded.version,data=excluded.data',(uid,v,json.dumps(p)));c.execute("UPDATE matches SET state='stale',error='Profile changed; refresh this match' WHERE uid=? AND state IN ('ready','matched','queued','working','failed')",(uid,));c.execute("UPDATE tasks SET state='cancelled' WHERE uid=? AND state='queued'",(uid,))
        return p
    def activate_demo(self,uid):
        now=time.time()
        with self.tx() as c:c.execute('INSERT OR IGNORE INTO sprints VALUES(?,?,?,?,?)',(uid,now,now+15*86400,'active','demo'))
    def _limit(self,s,now):
        day=min(15,int(max(0,now-s['start'])//86400)+1);return min(100,10+7*(min(day,7)-1)+6*max(0,day-7))
    def discover(self,uid,amount=3):
        with self.tx() as c:
            p=c.execute('SELECT * FROM profiles WHERE uid=?',(uid,)).fetchone();s=c.execute('SELECT * FROM sprints WHERE uid=?',(uid,)).fetchone();now=time.time()
            if not p:raise ValueError('Save your career profile first')
            if s and (s['state']!='active' or s['end']<=now):raise ValueError('Sprint has ended or is paused')
            max_jobs=self._limit(s,now) if s else 3
            existing=c.execute('SELECT m.job,m.state,m.artifact,j.seen FROM matches m JOIN jobs j ON j.id=m.job WHERE m.uid=?',(uid,)).fetchall();
            if s and s['mode']!='demo':credits.reconcile(c,uid);used=credits.used(c,uid)
            else:used=len(existing)
            remaining=max(0,max_jobs-used);known={r['job'] for r in existing};profile=json.loads(p['data']);pool=[]
            from .catalog import normalize
            fingerprint=lambda j:(normalize(j['company']).casefold(),normalize(j['title']).casefold(),normalize(j['location']).casefold(),digest(normalize(j['description']).casefold()))
            known_jobs=[json.loads(r['data']) for r in c.execute('SELECT j.data FROM jobs j JOIN matches m ON m.job=j.id WHERE m.uid=?',(uid,))]
            fingerprints={fingerprint(j) for j in known_jobs};urls={j['url'] for j in known_jobs if j.get('url')}
            for r in c.execute('SELECT * FROM jobs WHERE seen>?',(now-86400,)):
                j=json.loads(r['data']);
                if r['id'] in known or fingerprint(j) in fingerprints or (j.get('url') and j['url'] in urls) or (not j['demo'] and not j['verified']):continue
                if j['demo'] != (os.getenv('HD_DEMO','1')=='1'):continue
                fit=rank(profile,j)
                if fit:pool.append((fit['score'],r,j,fit))
            pool.sort(key=lambda x:(-x[0],x[2]['company'],x[2]['id']));out=[]
            for _,r,j,fit in pool:
                if len(out)>=min(remaining,max(0,min(amount,10))):break
                if fingerprint(j) in fingerprints or (j.get('url') and j['url'] in urls):continue
                fingerprints.add(fingerprint(j))
                if j.get('url'):urls.add(j['url'])
                mid=uuid.uuid4().hex; state='queued' if s or not existing and not out else 'matched';c.execute('INSERT INTO matches(id,uid,job,version,profile_version,state,fit,created,updated) VALUES(?,?,?,?,?,?,?,?,?)',(mid,uid,j['id'],r['version'],p['version'],state,json.dumps(fit),now,now));
                if state=='queued':c.execute('INSERT INTO tasks(id,match_id,uid,state,created,feedback) VALUES(?,?,?,?,?,?)',(uuid.uuid4().hex,mid,uid,'queued',now,''))
                if s and s['mode']!='demo':credits.change(c,uid,mid,'reserved','new match')
                out.append(mid)
            return out
    def enqueue(self,uid,mid,feedback=''):
        with self.tx() as c:
            m=c.execute('SELECT * FROM matches WHERE id=? AND uid=?',(mid,uid)).fetchone();p=c.execute('SELECT version,data FROM profiles WHERE uid=?',(uid,)).fetchone();s=c.execute('SELECT * FROM sprints WHERE uid=?',(uid,)).fetchone();now=time.time()
            if not m or not p:raise ValueError('Match not found')
            if m['state'] in ('queued','working'):return
            if m['state'] in ('applied','dismissed'):raise ValueError('Restore the match first')
            if s and (s['end']<=now or s['state']!='active'):raise ValueError('Sprint inactive')
            if not s:
                other=c.execute("SELECT 1 FROM matches WHERE uid=? AND id<>? AND (artifact IS NOT NULL OR state IN ('queued','working'))",(uid,mid)).fetchone()
                if other:raise ValueError('Free preview includes one PDF')
            if s and s['mode']!='demo':
                credits.reconcile(c,uid)
                if credits.used(c,uid,mid)>=self._limit(s,now):raise ValueError('Daily match allowance is full')
                if feedback and c.execute("SELECT count(*) FROM tasks WHERE uid=? AND revision=1 AND state IN ('queued','working','done')",(uid,)).fetchone()[0]>=5:raise ValueError('Sprint revision allowance reached')
            elif feedback and m['revision']>=5:raise ValueError('Revision allowance reached')
            j=c.execute('SELECT * FROM jobs WHERE id=?',(m['job'],)).fetchone();fit=rank(json.loads(p['data']),json.loads(j['data'])) if j else None
            if not fit or j['seen']<now-86400:raise ValueError('Job is no longer eligible or needs verification')
            if m['state']=='ready' and not feedback and m['version']==j['version'] and m['profile_version']==p['version']:return
            if s and s['mode']!='demo':
                credit=c.execute('SELECT state FROM credits WHERE match_id=?',(mid,)).fetchone()
                if not credit or credit['state']!='committed':credits.change(c,uid,mid,'reserved','prepare or retry')
            # An old artifact must never inherit the new evidence version.
            retained=m['artifact'] if m['version']==j['version'] and m['profile_version']==p['version'] else None
            c.execute("UPDATE matches SET state='queued',version=?,profile_version=?,fit=?,artifact=?,error=NULL,updated=? WHERE id=?",(j['version'],p['version'],json.dumps(fit),retained,now,mid));c.execute('INSERT INTO tasks(id,match_id,uid,state,created,feedback,revision) VALUES(?,?,?,?,?,?,?)',(uuid.uuid4().hex,mid,uid,'queued',now,feedback,int(bool(feedback))))
    def action(self,uid,mid,action):
        with self.tx() as c:
            m=c.execute('SELECT * FROM matches WHERE uid=? AND id=?',(uid,mid)).fetchone()
            if not m:raise ValueError('Match not found')
            if m['state'] in ('working','queued'):raise ValueError('Wait for preparation to finish')
            now=time.time()
            if action=='applied':
                if m['state'] not in ('ready','matched','stale','applied'):raise ValueError('Cannot mark this match applied')
                c.execute('INSERT OR IGNORE INTO applications VALUES(?,?,?,?)',(uid,mid,now,'Applied'));state='applied'
            elif action=='dismiss':
                if m['state']=='applied':raise ValueError('Undo applied first')
                state='dismissed'
            elif action=='restore':
                if m['state'] not in ('applied','dismissed'):return
                c.execute('DELETE FROM applications WHERE uid=? AND match_id=?',(uid,mid));p=c.execute('SELECT version FROM profiles WHERE uid=?',(uid,)).fetchone();j=c.execute('SELECT version,seen FROM jobs WHERE id=?',(m['job'],)).fetchone();state='ready' if m['artifact'] and p and j and p['version']==m['profile_version'] and j['version']==m['version'] and j['seen']>now-86400 else 'stale'
            else:raise ValueError('Invalid action')
            c.execute('UPDATE matches SET state=?,updated=? WHERE id=?',(state,now,mid))
    def state(self,uid):
        with self.tx() as c:
            p=c.execute('SELECT * FROM profiles WHERE uid=?',(uid,)).fetchone();s=c.execute('SELECT * FROM sprints WHERE uid=?',(uid,)).fetchone();rows=c.execute('SELECT m.*,j.data,j.version current_version,j.seen,a.applied FROM matches m JOIN jobs j ON j.id=m.job LEFT JOIN applications a ON a.match_id=m.id WHERE m.uid=? ORDER BY m.created DESC,m.id',(uid,)).fetchall();out=[]
            for r in rows:
                j=json.loads(r['data']);d={k:r[k] for k in ('id','state','created','updated','error','revision','applied')};d['job']=j;d['fit']=json.loads(r['fit']);d['artifact']=json.loads(r['artifact']) if r['artifact'] else None
                if d['artifact']:d['artifact'].pop('path',None)
                if d['state'] in ('ready','matched') and (r['current_version']!=r['version'] or r['seen']<time.time()-86400 or not p or r['profile_version']!=p['version']):
                    d['state']='stale';d['error']='Posting changed or needs re-verification'
                out.append(d)
            return dict(profile=json.loads(p['data']) if p else None,sprint=dict(s) if s else None,matches=out,mode='demo' if os.getenv('HD_DEMO','1')=='1' else 'approved catalog',ai=os.getenv('HD_ENABLE_AI')=='1')
    def reserve_ai(self,uid):
        with self.tx() as c:
            if c.execute('SELECT count(*) FROM ai_calls WHERE created>?',(time.time()-86400,)).fetchone()[0]>=int(os.getenv('HD_AI_DAILY_CALLS','30')):raise ValueError('Daily AI request limit reached')
            c.execute('INSERT INTO ai_calls VALUES(?,?,?)',(uuid.uuid4().hex,uid,time.time()))
    def work_once(self):
        now=time.time()
        with self.tx() as c:
            # Interrupted tasks recover, with bounded attempts. A task owns its artifact until commit.
            for t in c.execute("SELECT * FROM tasks WHERE state='working' AND lease<?",(now,)).fetchall():
                c.execute('UPDATE tasks SET state=? WHERE id=?',('queued' if t['attempt']<2 else 'failed',t['id']));c.execute("UPDATE matches SET state=?,error=? WHERE id=? AND state='working'",('queued' if t['attempt']<2 else 'failed','Interrupted preparation; retry if needed',t['match_id']))
            t=c.execute("SELECT * FROM tasks WHERE state='queued' ORDER BY created LIMIT 1").fetchone()
            if not t:return False
            m=c.execute('SELECT * FROM matches WHERE id=?',(t['match_id'],)).fetchone();p=c.execute('SELECT * FROM profiles WHERE uid=?',(t['uid'],)).fetchone();j=c.execute('SELECT * FROM jobs WHERE id=?',(m['job'],)).fetchone() if m else None;s=c.execute('SELECT * FROM sprints WHERE uid=?',(t['uid'],)).fetchone()
            if not m or not p or not j or m['state']!='queued' or m['profile_version']!=p['version'] or m['version']!=j['version'] or j['seen']<now-86400 or (s and (s['state']!='active' or s['end']<=now)):
                c.execute("UPDATE tasks SET state='cancelled' WHERE id=?",(t['id'],));
                if m and m['state']=='queued':c.execute("UPDATE matches SET state='stale',error='Evidence or sprint changed' WHERE id=?",(m['id'],))
                return True
            if s and s['mode']!='demo':
                credits.reconcile(c,t['uid'])
                credit=c.execute('SELECT state FROM credits WHERE match_id=?',(m['id'],)).fetchone()
                if not credit or credit['state']=='released':
                    c.execute("UPDATE tasks SET state='cancelled' WHERE id=?",(t['id'],));c.execute("UPDATE matches SET state='stale' WHERE id=?",(m['id'],));return True
            c.execute("UPDATE tasks SET state='working',lease=?,attempt=attempt+1 WHERE id=?",(now+300,t['id']));c.execute("UPDATE matches SET state='working',updated=? WHERE id=?",(now,m['id']))
        path=self.root/'pdf'/t['uid']/(t['id']+'-'+str(t['attempt']+1)+'.pdf');old=json.loads(m['artifact']) if m['artifact'] else None
        try:
            profile=json.loads(p['data']);job=json.loads(j['data']);
            if (s and s['mode']=='paid' and os.getenv('HD_ENABLE_AI')!='1') or (os.getenv('HD_ENV')=='production' and os.getenv('HD_ENABLE_AI')=='1' and not profile['preferences'].get('ai_consent')):raise ValueError('Paid preparation requires AI configuration and consent')
            if os.getenv('HD_ENV')=='production' and not job.get('demo'):
                from .source_policy import verify_application_page
                if not verify_application_page(job):raise ValueError('Employer application page could not be verified')
            authored,ids,mode,warnings=ai_select(profile,job,t['feedback'] or '',lambda:self.reserve_ai(t['uid']));artifact=render_pdf(authored,job,ids,path);artifact.update(path=str(path),filename=filename(profile,job),mode=mode,warnings=warnings)
            with self.tx() as c:
                cur=c.execute('SELECT * FROM matches WHERE id=?',(m['id'],)).fetchone();pv=c.execute('SELECT version FROM profiles WHERE uid=?',(t['uid'],)).fetchone();jv=c.execute('SELECT version,seen FROM jobs WHERE id=?',(m['job'],)).fetchone();task=c.execute('SELECT state,attempt FROM tasks WHERE id=?',(t['id'],)).fetchone();s=c.execute('SELECT * FROM sprints WHERE uid=?',(t['uid'],)).fetchone()
                if not cur or not pv or not jv or not task or task['state']!='working' or task['attempt']!=t['attempt']+1 or cur['state']!='working' or pv['version']!=p['version'] or jv['version']!=j['version'] or jv['seen']<time.time()-86400 or (s and (s['state']!='active' or s['end']<=time.time())):raise ValueError('Profile, posting or sprint changed during preparation')
                if t['revision'] and old and old.get('score') is not None and artifact['score'] is not None and artifact['score']<old['score']:raise ValueError('Revision had a lower match estimate; retained previous PDF')
                c.execute("UPDATE matches SET state='ready',artifact=?,updated=?,error=NULL,revision=revision+? WHERE id=?",(json.dumps(artifact),time.time(),t['revision'],m['id']));c.execute("UPDATE tasks SET state='done' WHERE id=?",(t['id'],))
                if s and s['mode']!='demo':credits.change(c,t['uid'],m['id'],'committed','PDF validated')
        except Exception as exc:
            path.unlink(missing_ok=True)
            # Do not include raw provider errors or secrets in user-visible text.
            msg=str(exc)[:200] if isinstance(exc,ValueError) else 'Preparation failed; check browser and AI configuration, then retry.'
            with self.tx() as c:
                changed=c.execute("UPDATE tasks SET state='failed' WHERE id=? AND state='working' AND attempt=?",(t['id'],t['attempt']+1)).rowcount
                if changed:
                    c.execute("UPDATE matches SET state=?,error=?,updated=? WHERE id=? AND state='working'",('ready' if old and t['revision'] else 'failed',msg,time.time(),m['id']))
                    if s and s['mode']!='demo':credits.reconcile(c,t['uid'])
        return True
