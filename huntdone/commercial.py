"""Checkout and entitlement service. No live charge without explicit launch gates."""
import hashlib,hmac,json,os,time,uuid
import httpx
from urllib.parse import urlsplit

PRICE=1500
DURATION=15*86400

def enabled():
    return os.getenv('HD_CHECKOUT','0')=='1' and os.getenv('HD_DEMO','1')=='0'

def check_launch():
    if not enabled():raise ValueError('Checkout is disabled')
    key=os.getenv('STRIPE_SECRET_KEY','')
    if not key.startswith(('sk_test_','sk_live_')) or not os.getenv('STRIPE_WEBHOOK_SECRET','').startswith('whsec_'):raise ValueError('Checkout not configured')
    if key.startswith('sk_live_'):
        from .security import production
        if not production() or os.getenv('HD_LAUNCH_APPROVED')!='1' or os.getenv('HD_ENABLE_AI')!='1':raise ValueError('Live checkout is blocked by launch gates')
    return key

def checkout(store,uid,origin):
    key=check_launch();now=time.time()
    with store.tx() as c:
        p=c.execute('SELECT data FROM profiles WHERE uid=?',(uid,)).fetchone()
        if not p:raise ValueError('Save your profile before purchasing')
        if key.startswith('sk_live_'):
            from .catalog import rank
            profile=json.loads(p['data']);viable=sum(bool(rank(profile,j)) for j in (json.loads(r['data']) for r in c.execute('SELECT data FROM jobs WHERE seen>?',(now-86400,))) if not j.get('demo') and j.get('verified'))
            if viable<10:raise ValueError('Not enough suitable current jobs to offer a paid sprint')
        if not c.execute("SELECT 1 FROM matches WHERE uid=? AND state='ready' AND artifact IS NOT NULL",(uid,)).fetchone():raise ValueError('Review your free tailored resume before purchasing')
        if c.execute('SELECT 1 FROM sprints WHERE uid=?',(uid,)).fetchone():raise ValueError('A sprint has already been purchased for this account')
        order=c.execute("SELECT * FROM orders WHERE uid=? AND state='pending'",(uid,)).fetchone()
        if order:
            if not order['session_id'] and now-order['created']>=23*3600:raise ValueError('Unresolved checkout requires support reconciliation')
            oid=order['id']
        else:
            oid=uuid.uuid4().hex;c.execute('INSERT INTO orders(id,uid,state,created) VALUES(?,?,?,?)',(oid,uid,'pending',now))
    # Retries use exactly the same parameters and key. Stripe handles concurrent creation.
    if order and order['session_id']:
        r=httpx.get('https://api.stripe.com/v1/checkout/sessions/'+order['session_id'],auth=(key,''),timeout=15);r.raise_for_status();data=r.json()
    else:
        fields={'mode':'payment','payment_method_types[0]':'card','line_items[0][price_data][currency]':'usd','line_items[0][price_data][unit_amount]':str(PRICE),'line_items[0][price_data][product_data][name]':'HuntDone 15-day job sprint','line_items[0][quantity]':'1','success_url':origin+'/?checkout=success','cancel_url':origin+'/?checkout=cancel','client_reference_id':oid,'metadata[order_id]':oid,'payment_intent_data[metadata][order_id]':oid}
        r=httpx.post('https://api.stripe.com/v1/checkout/sessions',auth=(key,''),headers={'Idempotency-Key':'huntdone-'+oid},data=fields,timeout=15);r.raise_for_status();data=r.json()
    if data.get('status')=='expired':
        with store.tx() as c:c.execute("UPDATE orders SET state='expired' WHERE id=? AND state='pending'",(oid,))
        raise ValueError('Checkout expired; try again')
    if data.get('status')!='open':raise ValueError('Payment is processing; refresh your dashboard')
    url=data.get('url','');u=urlsplit(url)
    if u.scheme!='https' or u.hostname!='checkout.stripe.com' or not str(data.get('id','')).startswith('cs_'):raise ValueError('Invalid checkout response')
    with store.tx() as c:c.execute("UPDATE orders SET session_id=? WHERE id=? AND state='pending'",(data['id'],oid))
    return url

def verify_event(raw,header,secret,now=None):
    now=time.time() if now is None else now
    try:
        fields=[x.split('=',1) for x in header.split(',')];t=int(next(v for k,v in fields if k=='t'));sigs=[v for k,v in fields if k=='v1']
    except (ValueError,StopIteration):raise ValueError('Invalid webhook signature')
    if abs(now-t)>300 or not secret:raise ValueError('Invalid webhook timestamp')
    expected=hmac.new(secret.encode(),str(t).encode()+b'.'+raw,hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected,s) for s in sigs):raise ValueError('Invalid webhook signature')
    event=json.loads(raw)
    if not isinstance(event,dict) or not str(event.get('id','')).startswith('evt_'):raise ValueError('Invalid event')
    return event

def fulfill(store,event,live=False):
    if event.get('livemode') is not live:raise ValueError('Wrong Stripe environment')
    typ=event.get('type');obj=event.get('data',{}).get('object',{});eid=event['id'];now=time.time()
    with store.tx() as c:
        if c.execute('SELECT 1 FROM payment_events WHERE id=?',(eid,)).fetchone():return 'duplicate'
        if typ in ('checkout.session.completed','checkout.session.async_payment_succeeded'):
            oid=obj.get('metadata',{}).get('order_id');order=c.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
            if not order:raise ValueError('Unknown order')
            if obj.get('client_reference_id')!=oid or obj.get('mode')!='payment' or obj.get('amount_total')!=PRICE or obj.get('currency')!='usd' or not str(obj.get('payment_intent','')).startswith('pi_') or not str(obj.get('id','')).startswith('cs_') or (order['session_id'] and order['session_id']!=obj.get('id')):raise ValueError('Payment does not match order')
            if obj.get('payment_status')!='paid':return 'awaiting payment'
            if order['state']=='pending':
                if c.execute('SELECT 1 FROM sprints WHERE uid=?',(order['uid'],)).fetchone():raise ValueError('Conflicting sprint; manual reconciliation required')
                if not c.execute('SELECT 1 FROM users WHERE id=?',(order['uid'],)).fetchone():raise ValueError('Account missing; manual reconciliation required')
                c.execute('INSERT INTO sprints VALUES(?,?,?,?,?)',(order['uid'],now,now+DURATION,'active','paid' if live else 'test'))
                c.execute("UPDATE orders SET state='paid',session_id=?,intent_id=? WHERE id=?",(obj['id'],obj['payment_intent'],oid))
                from .credits import reconcile
                reconcile(c,order['uid'])
            elif order['state']!='paid':raise ValueError('Order state requires reconciliation')
        elif typ=='checkout.session.expired':
            c.execute("UPDATE orders SET state='expired' WHERE id=? AND state='pending' AND session_id=?",(obj.get('metadata',{}).get('order_id'),obj.get('id')))
        elif typ in ('charge.refunded','charge.dispute.created'):
            order=c.execute('SELECT * FROM orders WHERE intent_id=?',(obj.get('payment_intent'),)).fetchone()
            if order and (typ=='charge.dispute.created' or obj.get('refunded') is True):
                c.execute("UPDATE sprints SET state='paused' WHERE uid=?",(order['uid'],));c.execute("UPDATE orders SET state=? WHERE id=?",('refunded' if typ=='charge.refunded' else 'disputed',order['id']))
        else:return 'ignored'
        c.execute('INSERT INTO payment_events VALUES(?,?,?)',(eid,typ,now))
    return 'processed'
