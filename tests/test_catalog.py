import httpx
import pytest
from huntdone import catalog
from huntdone.source_policy import get_items, job_country, posting_url, compensation
from huntdone.resume import SAMPLE, parse_profile
from huntdone.store import Store


def response(data, status=200):
    return httpx.Response(status, json=data, request=httpx.Request('GET', 'https://api.lever.co'))


def test_lever_pagination_and_failure():
    calls = []
    def get(url, **kwargs):
        offset = kwargs['params']['skip']; calls.append(offset)
        return response([{'id': str(i)} for i in range(offset, min(offset + 100, 101))])
    assert len(get_items('lever', 'https://api.lever.co', get)) == 101
    assert calls == [0, 100]
    def repeated(url, **kwargs):
        return response([{'id': str(i)} for i in range(100)])
    with pytest.raises(ValueError): get_items('lever', 'https://api.lever.co', repeated)
    def throttled(url, **kwargs): return response({}, 429)
    with pytest.raises(httpx.HTTPStatusError): get_items('lever', 'https://api.lever.co', throttled)
    with pytest.raises(ValueError): get_items('greenhouse', 'https://boards-api.greenhouse.io', lambda *a, **k: response({'jobs': [], 'meta': {'total': 1}}))


def test_lever_job_level_country_requirements_and_pay(monkeypatch):
    row = dict(id='abc', text='Backend Engineer Intern', country='CA', categories={'location':'Toronto, ON','commitment':'Intern'},
               descriptionPlain='Build services', lists=[{'text':'Requirements','content':'<li>Python and PostgreSQL</li>'}],
               applyUrl='https://jobs.lever.co/example/abc/apply?utm_source=x',
               salaryRange={'currency':'USD','interval':'per-hour-wage','min':30,'max':45})
    monkeypatch.setattr(catalog, 'get_items', lambda *a: [row])
    job = catalog.fetch_board({'provider':'lever','slug':'example','company':'Example','country':'US'})[0]
    assert job['country']=='CA' and job['pay_min']==30 and job['kind']=='internship'
    assert 'Python' in job['requirements'] and 'PostgreSQL' in job['requirements']
    assert job['url']=='https://jobs.lever.co/example/abc/apply'
    assert job['verification_kind']=='listed_on_employer_board'
    p=parse_profile(SAMPLE); p['preferences']={'authorization':'unrestricted','uncertain':True}
    assert catalog.rank(p,job) is None
    row['country']='US'; row['categories']['location']='Phoenix, AZ'
    job=catalog.fetch_board({'provider':'lever','slug':'example','company':'Example'})[0]
    assert catalog.rank(p,job)
    p['preferences']['intern_pay']=35
    assert catalog.rank(p,job) is None


def test_ashby_listing_and_safe_urls(monkeypatch):
    row=dict(title='Software Engineer',location='Phoenix, AZ',employmentType='FullTime',isListed=True,
             address={'postalAddress':{'addressCountry':'USA'}},descriptionPlain='Python and SQL',
             applyUrl='https://jobs.ashbyhq.com/example/abc/apply')
    monkeypatch.setattr(catalog,'get_items',lambda *a:[row,{**row,'isListed':False}])
    jobs=catalog.fetch_board({'provider':'ashby','slug':'example','company':'Example'})
    assert len(jobs)==1 and jobs[0]['id']=='ashby:example:abc'
    assert jobs[0]['country']=='US'
    assert posting_url('lever','example','https://jobs.lever.co/other/abc','abc') is None
    assert posting_url('lever','example','https://jobs.lever.co/example','abc') is None
    assert posting_url('lever','example','https://evil.jobs.lever.co/example/abc','abc') is None
    assert posting_url('lever','example','https://jobs.lever.co/example/other','abc') is None
    assert posting_url('ashby','example','https://jobs.ashbyhq.com/example/other','abc') is None
    assert job_country(None,'Remote, US')=='US' and job_country(None,'Remote')=='unknown'
    assert job_country(None,'London, UK')=='unknown'
    assert job_country(None,'London or Phoenix, AZ')=='unknown'


def test_compensation_uses_only_correct_currency_and_period():
    item={'salaryRange':{'currency':'CAD','interval':'per-hour-wage','min':40,'max':50}}
    assert compensation('lever',item,'internship')==('Not stated',None)
    item['salaryRange']['currency']='USD'
    assert compensation('lever',item,'fulltime')==('Not stated',None)
    item={'compensation':{'summaryComponents':[{'compensationType':'EquityPercentage','minValue':1,'maxValue':2}, {'compensationType':'Salary','currencyCode':'USD','interval':'1 YEAR','minValue':95000,'maxValue':125000}]}}
    assert compensation('ashby',item,'fulltime')[1]==95000


def test_authorization_and_academic_uncertainty():
    p=parse_profile(SAMPLE); p['preferences']={'authorization':'temporary','uncertain':True,'graduation':'2027-10'}
    j=catalog.example_jobs()[0]
    assert catalog.rank(p,{**j,'description':'Fall 2027 internship. Must return to school. '+j['description']}) is None
    assert catalog.rank(p,{**j,'description':'OPT not accepted. '+j['description']}) is None
    assert catalog.rank(p,{**j,'description':'No visa sponsorship. '+j['description']})['uncertainties']
    p['preferences']['uncertain']=False
    assert catalog.rank(p,{**j,'description':'No visa sponsorship. '+j['description']}) is None
    p['preferences']['authorization']='unrestricted'
    assert catalog.rank(p,{**j,'description':'US citizens only. '+j['description']}) is None


def test_snapshot_removal_preserves_history_and_prevents_wasted_ai(tmp_path, monkeypatch):
    monkeypatch.setenv('HD_DEMO','0'); s=Store(tmp_path)
    uid=s.create_user('example@example.invalid','long-password')
    s.save_profile(uid,SAMPLE,{'authorization':'unrestricted','uncertain':True})
    board={'provider':'lever','slug':'example'}
    j={**catalog.example_jobs()[0],'id':'lever:example:abc','demo':False,'verified':True}
    other={**j,'id':'lever:other:abc','company':'Z Different employer'}
    s.refresh_board(board,[j]);s.refresh_board({'provider':'lever','slug':'other'},[other])
    assert len(s.discover(uid,2))==2
    s.refresh_board(board,[])
    with s.tx() as c:
        row=c.execute('SELECT seen FROM jobs WHERE id=?',(j['id'],)).fetchone(); assert row['seen']==0
        assert c.execute('SELECT seen FROM jobs WHERE id=?',(other['id'],)).fetchone()['seen']>0
        mid=c.execute('SELECT id FROM matches WHERE job=?',(j['id'],)).fetchone()['id']
        c.execute("UPDATE tasks SET state='cancelled'")
        c.execute("UPDATE tasks SET state='queued' WHERE match_id=?",(mid,))
        c.execute("UPDATE matches SET state='queued' WHERE id=?",(mid,))
    import huntdone.store as store_module
    def fail(*args,**kwargs): pytest.fail('Stale job must not call AI')
    monkeypatch.setattr(store_module,'ai_select',fail)
    assert s.work_once()
    assert next(m for m in s.state(uid)['matches'] if m['id']==mid)['state']=='stale'
    with pytest.raises(ValueError):s.enqueue(uid,mid)
    s.refresh_board(board,[j]);s.enqueue(uid,mid)
    assert next(m for m in s.state(uid)['matches'] if m['id']==mid)['state']=='queued'


def test_changed_ready_pdf_can_be_reprepared(tmp_path,monkeypatch):
    monkeypatch.setenv('HD_DEMO','1');s=Store(tmp_path);s.seed();uid=s.create_user('example@example.invalid','long-password');s.save_profile(uid,SAMPLE,{'authorization':'unrestricted'});s.activate_demo(uid)
    mid=s.discover(uid,1)[0]
    with s.tx() as c:
        row=c.execute('SELECT job FROM matches WHERE id=?',(mid,)).fetchone()
        j=next(x for x in catalog.example_jobs() if x['id']==row['job'])
        c.execute("UPDATE matches SET state='ready' WHERE id=?",(mid,));c.execute("UPDATE tasks SET state='done'")
        s.upsert(c,{**j,'description':j['description']+' Updated job responsibilities.'})
    assert s.state(uid)['matches'][0]['state']=='stale'
    s.enqueue(uid,mid)
    assert s.state(uid)['matches'][0]['state']=='queued'


def test_blank_and_duplicate_board_configuration(monkeypatch):
    monkeypatch.setenv('HD_APPROVED_BOARDS','')
    assert catalog.approved_boards()==[]
    monkeypatch.setenv('HD_APPROVED_BOARDS','[{"provider":"lever","slug":"example","company":"Example"},{"provider":"lever","slug":"EXAMPLE","company":"Example"}]')
    with pytest.raises(ValueError): catalog.approved_boards()


def test_remote_preference_does_not_admit_hybrid():
    p=parse_profile(SAMPLE); p['preferences']={'location':'Remote only','authorization':'unrestricted'}
    job={**catalog.example_jobs()[0],'demo':False,'location':'Remote, US','workplace_type':'Hybrid'}
    assert catalog.rank(p,job) is None
    assert catalog.rank(p,{**job,'workplace_type':'Remote'})


def test_changed_evidence_does_not_restore_old_pdf_on_failure(tmp_path,monkeypatch):
    monkeypatch.setenv('HD_DEMO','1');monkeypatch.setenv('HD_ENABLE_AI','0')
    s=Store(tmp_path);s.seed();uid=s.create_user('example@example.invalid','long-password');s.save_profile(uid,SAMPLE,{'authorization':'unrestricted'});s.activate_demo(uid)
    mid=s.discover(uid,1)[0]; assert s.work_once()
    original=s.state(uid)['matches'][0];assert original['state']=='ready' and original['artifact']
    with s.tx() as c:s.upsert(c,{**original['job'],'description':original['job']['description']+' Updated responsibilities.'})
    s.enqueue(uid,mid,'Tailor for updated posting')
    import huntdone.store as module
    def fail(*args,**kwargs):raise ValueError('Synthetic rendering failure')
    monkeypatch.setattr(module,'render_pdf',fail);assert s.work_once()
    updated=s.state(uid)['matches'][0];assert updated['state']=='failed' and updated['artifact'] is None


def test_unprepared_match_stale_after_profile_change(tmp_path,monkeypatch):
    monkeypatch.setenv('HD_DEMO','1');s=Store(tmp_path);s.seed();uid=s.create_user('example@example.invalid','long-password');s.save_profile(uid,SAMPLE,{'authorization':'unrestricted'});s.discover(uid,3)
    assert any(m['state']=='matched' for m in s.state(uid)['matches'])
    s.save_profile(uid,SAMPLE,{'authorization':'unrestricted','location':'Phoenix'})
    assert all(m['state']=='stale' for m in s.state(uid)['matches'])
