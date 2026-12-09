"""Server-side account verification, password reset and abuse protection."""
import os,time,secrets,hashlib,smtplib,ssl,re
from email.message import EmailMessage
from .catalog import digest

def production():return os.getenv('HD_ENV','local')=='production'

def validate_config(origin):
    if not production():return
    from urllib.parse import urlsplit
    u=urlsplit(origin)
    if u.scheme!='https' or not u.hostname or u.path or u.query or u.fragment or u.username:raise RuntimeError('Production requires an HTTPS origin')
    for k in ('HD_DATABASE_URL','HD_SMTP_HOST','HD_SMTP_FROM','HD_SMTP_USER','HD_SMTP_PASSWORD'):
        if not os.getenv(k):raise RuntimeError('Missing production configuration: '+k)
    if os.getenv('HD_DEMO','1')!='0':raise RuntimeError('Production requires HD_DEMO=0')
    if not os.getenv('HD_DATABASE_URL','').startswith(('postgresql://','postgres://')):raise RuntimeError('Production requires PostgreSQL')

def rate(store,key,limit,seconds):
    now=time.time();key=digest(key)
    with store.tx() as c:
        r=c.execute('SELECT * FROM rate_limits WHERE key=?',(key,)).fetchone()
        if not r or now-r['window']>=seconds:
            c.execute('INSERT INTO rate_limits VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET "window"=excluded."window",hits=excluded.hits',(key,now,1));return True
        if r['hits']>=limit:return False
        c.execute('UPDATE rate_limits SET hits=hits+1 WHERE key=?',(key,));return True

def send_mail(address,subject,body):
    msg=EmailMessage();msg['From']=os.environ['HD_SMTP_FROM'];msg['To']=address;msg['Subject']=subject;msg.set_content(body)
    with smtplib.SMTP_SSL(os.environ['HD_SMTP_HOST'],int(os.getenv('HD_SMTP_PORT','465')),timeout=15,context=ssl.create_default_context()) as smtp:
        smtp.login(os.environ['HD_SMTP_USER'],os.environ['HD_SMTP_PASSWORD']);smtp.send_message(msg)

def issue(store,email,kind):
    email=email.strip().lower();token=secrets.token_urlsafe(32);now=time.time()
    with store.tx() as c:
        user=c.execute('SELECT id FROM users WHERE email=?',(email,)).fetchone()
        if not user:return
        if kind=='verify' and c.execute('SELECT 1 FROM verified_users WHERE uid=?',(user['id'],)).fetchone():return
        c.execute('DELETE FROM auth_tokens WHERE uid=? AND kind=?',(user['id'],kind));c.execute('INSERT INTO auth_tokens VALUES(?,?,?,?)',(digest(token),user['id'],kind,now+1800))
    send_mail(email,'HuntDone account verification' if kind=='verify' else 'HuntDone password reset',f'Your one-time code: {token}\n\nPaste it into HuntDone. It expires in 30 minutes. If you did not request this, ignore this email.')

def consume(store,token,kind,password=None):
    with store.tx() as c:
        r=c.execute('SELECT * FROM auth_tokens WHERE token=? AND kind=? AND expires>?',(digest(token),kind,time.time())).fetchone()
        if not r:raise ValueError('Invalid or expired code')
        if kind=='verify':c.execute('INSERT OR IGNORE INTO verified_users VALUES(?,?)',(r['uid'],time.time()))
        else:
            if not password or not 10<=len(password)<=256:raise ValueError('Use at least 10 characters')
            salt=secrets.token_hex(16);encoded=salt+':'+hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
            c.execute('UPDATE users SET password=? WHERE id=?',(encoded,r['uid']));c.execute('DELETE FROM sessions WHERE uid=?',(r['uid'],))
        c.execute('DELETE FROM auth_tokens WHERE uid=? AND kind=?',(r['uid'],kind))

def verified(store,uid):
    with store.tx() as c:return bool(c.execute('SELECT 1 FROM verified_users WHERE uid=?',(uid,)).fetchone())
