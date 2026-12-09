import hashlib,hmac,json,os,time,uuid
import pytest
from huntdone.store import Store
from huntdone.resume import SAMPLE,parse_profile,select_facts
from huntdone.catalog import example_jobs
from huntdone import commercial,security,authoring,scheduler
from huntdone.source_policy import verify_application_page
from huntdone.server import create_app
from fastapi.testclient import TestClient

@pytest.fixture
def account(tmp_path,monkeypatch):
    monkeypatch.setenv('HD_DEMO','0');monkeypatch.setenv('HD_ENABLE_AI','0');monkeypatch.delenv('HD_DATABASE_URL',raising=False)
    s=Store(tmp_path);u=s.create_user('candidate@example.invalid','a-long-password');s.save_profile(u,SAMPLE,{'authorization':'unrestricted','uncertain':True})
    with s.tx() as c:
        for j in example_jobs():s.upsert(c,{**j,'id':'real-'+j['id'],'demo':False,'verified':True})
    return s,u

def order_event(s,u):
    oid=uuid.uuid4().hex
    with s.tx() as c:c.execute('INSERT INTO orders(id,uid,state,created,session_id) VALUES(?,?,?,?,?)',(oid,u,'pending',time.time(),'cs_fixture'))
    return {'id':'evt_fixture','livemode':False,'type':'checkout.session.completed','data':{'object':{'id':'cs_fixture','metadata':{'order_id':oid},'client_reference_id':oid,'mode':'payment','amount_total':1500,'currency':'usd','payment_intent':'pi_fixture','payment_status':'paid'}}}

def test_webhook_signature_and_replay(account):
    s,u=account;event=order_event(s,u);raw=json.dumps(event).encode();ts=int(time.time());secret='whsec_fixture';sig=hmac.new(secret.encode(),str(ts).encode()+b'.'+raw,hashlib.sha256).hexdigest()
    assert commercial.verify_event(raw,f't={ts},v1={sig}',secret)==event
    with pytest.raises(ValueError):commercial.verify_event(raw+b' ',f't={ts},v1={sig}',secret)
    with pytest.raises(ValueError):commercial.verify_event(raw,f't={ts},v1={sig}',secret,ts+301)
    assert commercial.fulfill(s,event)=='processed';start=s.state(u)['sprint']['start'];assert commercial.fulfill(s,event)=='duplicate'
    assert commercial.fulfill(s,{**event,'id':'evt_new'})=='processed';assert s.state(u)['sprint']['start']==start
    assert s.state(u)['sprint']['end']-start==15*86400

def test_wrong_amount_and_unpaid(account):
    s,u=account;e=order_event(s,u);obj=e['data']['object'];obj['amount_total']=1499
    with pytest.raises(ValueError):commercial.fulfill(s,e)
    obj['amount_total']=1500;obj['payment_status']='unpaid';assert commercial.fulfill(s,e)=='awaiting payment';assert s.state(u)['sprint'] is None
    obj['payment_status']='paid';assert commercial.fulfill(s,e)=='processed'

def test_refund_pauses(account):
    s,u=account;commercial.fulfill(s,order_event(s,u));commercial.fulfill(s,{'id':'evt_refund','livemode':False,'type':'charge.refunded','data':{'object':{'payment_intent':'pi_fixture','refunded':True}}});assert s.state(u)['sprint']['state']=='paused'
    with pytest.raises(ValueError):s.discover(u,10)

def test_scheduler_without_browser(account,monkeypatch):
    s,u=account;commercial.fulfill(s,order_event(s,u));monkeypatch.setattr(scheduler,'approved_boards',lambda:[]);scheduler.tick(s);assert len(s.state(u)['matches'])==7
    scheduler.tick(s);assert len(s.state(u)['matches'])==7
    with s.tx() as c:c.execute('UPDATE sprints SET end=? WHERE uid=?',(time.time()-1,u));c.execute('DELETE FROM scheduler_runs')
    scheduler.tick(s);assert s.state(u)['sprint']['state']=='expired'

def test_account_tokens_single_use(account,monkeypatch):
    s,u=account;mail=[];monkeypatch.setattr(security,'send_mail',lambda a,b,c:mail.append(c));security.issue(s,'candidate@example.invalid','verify');token=mail[-1].splitlines()[0].split(': ')[1];security.consume(s,token,'verify');assert security.verified(s,u)
    with pytest.raises(ValueError):security.consume(s,token,'verify')
    session=s.session(u);security.issue(s,'candidate@example.invalid','reset');token=mail[-1].splitlines()[0].split(': ')[1];security.consume(s,token,'reset','different-long-password');assert s.uid(session) is None;assert s.login('candidate@example.invalid','different-long-password')==u

def test_rate_limits(account):
    s,u=account;assert security.rate(s,'fixture',2,60);assert security.rate(s,'fixture',2,60);assert not security.rate(s,'fixture',2,60)

def test_ai_author_and_review(monkeypatch):
    p=parse_profile(SAMPLE);j=example_jobs()[0];ids=select_facts(p,j);f=next(f for f in p['facts'] if f['id'] in ids and f['kind']=='bullet');responses=iter([{'fact_ids':ids,'rewrites':[{'fact_id':f['id'],'text':f['text']+' 500%'}]},{'approved_ids':[f['id']],'relevant':True}]);monkeypatch.setattr(authoring,'call_model',lambda *args:next(responses));a,out,mode,warnings=authoring.author(p,j,'',None);assert a['facts']==p['facts'] and warnings and out==ids

def test_ai_independent_rejection(monkeypatch):
    p=parse_profile(SAMPLE);j=example_jobs()[0];ids=select_facts(p,j);f=next(f for f in p['facts'] if f['id'] in ids and f['kind']=='bullet');responses=iter([{'fact_ids':ids,'rewrites':[{'fact_id':f['id'],'text':'Owned the entire initiative independently.'}]},{'approved_ids':[],'relevant':True}]);monkeypatch.setattr(authoring,'call_model',lambda *args:next(responses));a,*_=authoring.author(p,j,'',None);assert a['facts']==p['facts']

def test_direct_page_reachability():
    from types import SimpleNamespace
    j={'id':'lever:example:abc','url':'https://jobs.lever.co/example/abc/apply'}
    assert verify_application_page(j,lambda *a,**k:SimpleNamespace(status_code=200,text='Application form'))
    assert not verify_application_page(j,lambda *a,**k:SimpleNamespace(status_code=200,text='This job is no longer available'))
    assert not verify_application_page(j,lambda *a,**k:SimpleNamespace(status_code=404,text=''))
    assert not verify_application_page({**j,'url':'https://example.com/'})

def test_checkout_disabled_default(tmp_path,monkeypatch):
    monkeypatch.setenv('HD_DEMO','1');monkeypatch.setenv('HD_CHECKOUT','0');app=create_app(tmp_path,start_worker=False);client=TestClient(app,headers={'Origin':'http://127.0.0.1:8000'});assert client.post('/api/demo').status_code==200;assert client.post('/api/checkout').status_code==400;assert client.post('/api/webhooks/stripe').status_code==404

def test_postgres_opt_in(tmp_path,monkeypatch):
    dsn=os.getenv('HD_TEST_POSTGRES')
    if not dsn:pytest.skip('Dedicated PostgreSQL test database not configured')
    monkeypatch.setenv('HD_DATABASE_URL',dsn);monkeypatch.setenv('HD_DEMO','1');s=Store(tmp_path);uid=s.create_user(uuid.uuid4().hex+'@example.invalid','a-long-password');s.seed();s.save_profile(uid,SAMPLE,{'authorization':'unrestricted'});s.activate_demo(uid);assert s.discover(uid,3);assert len(s.state(uid)['matches'])==3;assert s.uid(s.session(uid))==uid

def test_paid_ledger_releases_only_confirmed_closure_and_failed_reservations(account):
    from huntdone import credits
    s,u=account;commercial.fulfill(s,order_event(s,u));ids=s.discover(u,10);assert ids
    with s.tx() as c:
        assert credits.used(c,u)==len(ids)
        m=ids[0];credits.change(c,u,m,'committed','fixture PDF validated');c.execute("UPDATE matches SET state='ready' WHERE id=?",(m,));job=c.execute('SELECT job FROM matches WHERE id=?',(m,)).fetchone()['job'];c.execute('UPDATE jobs SET seen=? WHERE id=?',(time.time()-90000,job));credits.reconcile(c,u);assert credits.used(c,u)==len(ids)
        c.execute('UPDATE jobs SET seen=0 WHERE id=?',(job,));credits.reconcile(c,u);credits.reconcile(c,u);assert credits.used(c,u)==len(ids)-1;assert c.execute("SELECT count(*) FROM credit_events WHERE reason='closed replacement'").fetchone()[0]==1
        c.execute("UPDATE matches SET state='failed' WHERE id=?",(ids[1],));credits.reconcile(c,u);assert credits.used(c,u)==len(ids)-2

def test_checkout_server_price_and_retry(account,monkeypatch):
    s,u=account;monkeypatch.setenv('HD_CHECKOUT','1');monkeypatch.setenv('STRIPE_SECRET_KEY','sk_test_fixture');monkeypatch.setenv('STRIPE_WEBHOOK_SECRET','whsec_fixture');mid=s.discover(u,1)[0]
    with s.tx() as c:c.execute("UPDATE matches SET state='ready',artifact='{}' WHERE id=?",(mid,))
    from types import SimpleNamespace
    payload={'id':'cs_fixture','status':'open','url':'https://checkout.stripe.com/c/pay/test'};seen=[]
    def post(url,**kw):seen.append(kw);return SimpleNamespace(raise_for_status=lambda:None,json=lambda:payload)
    monkeypatch.setattr(commercial.httpx,'post',post);monkeypatch.setattr(commercial.httpx,'get',lambda *a,**k:SimpleNamespace(raise_for_status=lambda:None,json=lambda:payload))
    assert commercial.checkout(s,u,'http://127.0.0.1:8000')==payload['url'];assert commercial.checkout(s,u,'http://127.0.0.1:8000')==payload['url'];assert len(seen)==1;assert seen[0]['data']['line_items[0][price_data][unit_amount]']=='1500';assert seen[0]['data']['mode']=='payment';assert seen[0]['headers']['Idempotency-Key'].startswith('huntdone-')
