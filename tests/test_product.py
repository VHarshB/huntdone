import json, time, hashlib, concurrent.futures
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from huntdone.server import create_app
from huntdone.resume import SAMPLE,parse_profile,select_facts,validate_selection,render_pdf,extract_file,filename
from huntdone.catalog import example_jobs,rank
from huntdone.store import Store
ORIGIN={'Origin':'http://127.0.0.1:8000'}
@pytest.fixture
def app(tmp_path,monkeypatch):
    monkeypatch.setenv('HD_DEMO','1');monkeypatch.setenv('HD_ENABLE_AI','0');return create_app(tmp_path,start_worker=False)

def demo(app):
    c=TestClient(app,headers=ORIGIN);assert c.post('/api/demo').status_code==200;return c

def test_lifecycle(app):
    c=demo(app);store=app.state.store;initial=c.get('/api/state').json();assert len(initial['matches'])==3
    assert c.post('/api/discover',json={'count':10}).json()['new']>0
    state=c.get('/api/state').json();assert set(m['id'] for m in initial['matches'])<=set(m['id'] for m in state['matches'])
    assert c.post('/api/discover',json={'count':10}).json()['new']==0
    mid=state['matches'][0]['id'];assert c.get('/api/state').json()==state
    assert c.get('/api/export').text.count('\n')==1
    assert store.work_once();ready=next(m for m in c.get('/api/state').json()['matches'] if m['state']=='ready');mid=ready['id'];pdf=c.get('/api/pdf/'+mid+'?download=true');assert pdf.status_code==200;assert ready['artifact']['filename'] in pdf.headers['content-disposition'];assert hashlib.sha256(pdf.content).hexdigest()==ready['artifact']['sha256'];assert ready['artifact']['pages']==1
    assert c.get('/api/export').text.count('\n')==1
    for action in ['applied','applied','restore','applied']:assert c.post(f'/api/matches/{mid}/{action}').status_code==200
    assert c.get('/api/export').text.count('\n')==2
    assert c.post('/api/discover',json={'count':10}).json()['new']==0
    other=demo(app);assert other.get('/api/pdf/'+mid).status_code==404;assert other.post(f'/api/matches/{mid}/dismiss').status_code==400
    assert c.delete('/api/account').status_code==200;assert c.get('/api/state').status_code==401

def test_csrf(app):
    c=TestClient(app);assert c.post('/api/demo').status_code==403;assert c.get('/api/state').status_code==401

def test_preview_limit(app):
    c=TestClient(app,headers=ORIGIN);assert c.post('/api/signup',json={'email':'a@example.com','password':'longpassword123'}).status_code==200
    prefs={'authorization':'unrestricted'};assert c.put('/api/profile',json={'text':SAMPLE,'preferences':prefs}).status_code==200
    assert c.post('/api/discover',json={'count':10}).json()['new']==3
    rows=c.get('/api/state').json()['matches'];assert sum(m['state']=='queued' for m in rows)==1
    m=next(m for m in rows if m['state']=='matched');assert c.post(f"/api/matches/{m['id']}/prepare",json={}).status_code==400

def test_duplicate_concurrent(app):
    c=demo(app);s=app.state.store;uid=s.uid(c.cookies['hd_session'])
    with concurrent.futures.ThreadPoolExecutor(2) as ex: list(ex.map(lambda _:s.discover(uid,10),range(2)))
    ids=[m['job']['id'] for m in s.state(uid)['matches']];assert len(ids)==len(set(ids)) and len(ids)<=10

def test_profile_change(app):
    c=demo(app);s=app.state.store;s.work_once();p=c.get('/api/state').json()['profile'];p['preferences']['roles']='Backend engineering';c.put('/api/profile',json={'text':p['source'],'preferences':p['preferences']});rows=c.get('/api/state').json()['matches'];assert all(x['state']=='stale' for x in rows)

def test_facts_and_pdf(tmp_path):
    p=parse_profile(SAMPLE);jobs=example_jobs()[:2];results=[]
    for j in jobs:
        ids=select_facts(p,j);path=tmp_path/filename(p,j);r=render_pdf(p,j,ids,path);assert r['pages']==1 and r['score']>=70;results.append(r)
    assert results[0]['fact_ids']!=results[1]['fact_ids'];assert results[0]['sha256']!=results[1]['sha256']
    with pytest.raises(ValueError):validate_selection(p,['invented'])
    with pytest.raises(ValueError):extract_file(b'bad','resume.pdf')

def test_rank_hard_and_uncertain():
    p=parse_profile(SAMPLE);p['preferences']={'authorization':'temporary','kind':'both','graduation':'2027-05','uncertain':True};j=example_jobs()[0];assert rank(p,j)
    assert rank(p,{**j,'description':'US citizens only. '+j['description']}) is None
    assert rank(p,{**j,'description':'Summer 2027 internship. Must return to school. '+j['description']}) is None
    p['preferences']['uncertain']=False;assert rank(p,{**j,'timing_known':False}) is None

def test_failed_revision_keeps_old(app,monkeypatch):
    c=demo(app);s=app.state.store;s.work_once();m=next(m for m in c.get('/api/state').json()['matches'] if m['state']=='ready');c.post(f"/api/matches/{m['id']}/prepare",json={'feedback':'Python'});
    # Process other queued tasks first, then fail the revision.
    while True:
        with s.tx() as db:t=db.execute("SELECT * FROM tasks WHERE state='queued' ORDER BY created LIMIT 1").fetchone()
        if not t or t['revision']:break
        s.work_once()
    import huntdone.store as module
    def fail(*args,**kwargs):raise ValueError('Test failed revision')
    monkeypatch.setattr(module,'render_pdf',fail);s.work_once();after=next(x for x in c.get('/api/state').json()['matches'] if x['id']==m['id']);assert after['state']=='ready' and after['artifact']['sha256']==m['artifact']['sha256']

def test_authored_rejects_new_metric_and_cross_fact():
    from huntdone.resume import validate_authored
    p=parse_profile(SAMPLE);job=example_jobs()[0];ids=select_facts(p,job);f=next(x for x in p['facts'] if x['id'] in ids and x['kind']=='bullet' and 'REST APIs' in x['text'])
    draft={'fact_ids':ids,'rewrites':[{'fact_id':f['id'],'text':'Built REST APIs in Python and FastAPI to automate 90% of workflows.'}]}
    revised,_,warnings=validate_authored(p,draft);assert warnings and revised['facts']==p['facts']

def test_queue_recovery(app):
    c=demo(app);s=app.state.store
    with s.tx() as db:
        t=db.execute("SELECT * FROM tasks WHERE state='queued' ORDER BY created LIMIT 1").fetchone();db.execute("UPDATE tasks SET state='working',attempt=1,lease=? WHERE id=?",(time.time()-1,t['id']));db.execute("UPDATE matches SET state='working' WHERE id=?",(t['match_id'],))
    assert s.work_once();assert next(x for x in c.get('/api/state').json()['matches'] if x['id']==t['match_id'])['state']=='ready'

def test_pdf_upload(app,tmp_path):
    c=demo(app);p=parse_profile(SAMPLE);j=example_jobs()[0];path=tmp_path/'test.pdf';render_pdf(p,j,select_facts(p,j),path);r=c.post('/api/profile/extract',files={'file':('test.pdf',path.read_bytes(),'application/pdf')});assert r.status_code==200 and 'Alex Morgan' in r.json()['text']
