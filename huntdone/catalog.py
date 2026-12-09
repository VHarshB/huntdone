import re, hashlib, html, json, os
from urllib.parse import urlparse
import httpx
SKILLS=['Python','Java','JavaScript','TypeScript','React','Next.js','Node.js','FastAPI','Django','Spring Boot','SQL','PostgreSQL','MongoDB','Redis','Docker','Kubernetes','AWS','Git','REST APIs','C++','C#','Go','Rust','Linux','Testing','Machine Learning','PyTorch','TensorFlow','HTML','CSS','Selenium','Distributed Systems']
def has(text, term):
    return bool(re.search(r'(?<![\w])'+re.escape(term)+r'(?![\w])',text,re.I))
def skills(text): return [s for s in SKILLS if has(text,s)]
def normalize(text): return re.sub(r'\s+',' ',str(text)).strip()
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def clean_html(s): return normalize(html.unescape(re.sub(r'<[^>]*>',' ',s or '')))
def example_jobs():
    rows=[('01','Northstar Studio','Frontend Engineering Intern','San Francisco, CA','internship','React, TypeScript, CSS, REST APIs','Build accessible product interfaces and test components.'),('02','Relay Systems','Backend Engineer — New Grad','Phoenix, AZ','fulltime','Python, FastAPI, PostgreSQL, Docker, REST APIs','Build reliable services and database integrations.'),('03','Fieldwork Labs','Full Stack Engineering Intern','Remote, US','internship','React, Node.js, TypeScript, SQL','Ship end-to-end web features.'),('04','Atlas Circuit','Software Engineer I','Seattle, WA','fulltime','Java, SQL, Testing, Git','Develop and test software services.'),('05','Signal Foundry','Applied AI Engineering Intern','Boston, MA','internship','Python, Machine Learning, FastAPI','Develop AI-powered applications.'),('06','Meridian Compute','Infrastructure Engineer — New Grad','Austin, TX','fulltime','Linux, Docker, Go, Kubernetes','Improve deployment reliability.'),('07','Common Thread','Backend Engineering Intern','Remote, US','internship','Python, Django, PostgreSQL, REST APIs','Develop backend workflows.'),('08','Orbit Workshop','Frontend Engineer — New Grad','New York, NY','fulltime','JavaScript, React, HTML, CSS','Build responsive software interfaces.')]
    return [dict(id='demo-'+i,company=c,title=t,location=l,kind=k,description='Required: '+s+'. '+d,requirements=s.split(', '),url=None,verified=False,demo=True,pay='$30–45/hr' if k=='internship' else '$95k–125k/year',country='US',pay_min=30 if k=='internship' else 95000,timing_known=True,auth_known=True) for i,c,t,l,k,s,d in rows]
def approved_boards():
    data=json.loads(os.getenv('HD_APPROVED_BOARDS','[]'))
    if not isinstance(data,list) or len(data)>100: raise ValueError('Invalid board config')
    return data

def fetch_board(board):
    # Admin-defined boards only; no arbitrary user URL fetching.
    provider,slug=board['provider'],board['slug']
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',slug): raise ValueError('Invalid board slug')
    urls={'greenhouse':f'https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true','lever':f'https://api.lever.co/v0/postings/{slug}?mode=json','ashby':f'https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true'}
    if provider not in urls: raise ValueError('Unsupported provider')
    r=httpx.get(urls[provider],timeout=15,follow_redirects=False); r.raise_for_status(); raw=r.json(); items=raw if provider=='lever' else raw['jobs']; out=[]
    for item in items:
        if provider=='greenhouse': title=item['title']; location=item.get('location',{}).get('name',''); desc=clean_html(item.get('content')); url=item.get('absolute_url'); id=str(item['id'])
        elif provider=='lever': title=item['text']; location=item.get('categories',{}).get('location',''); desc=clean_html(item.get('descriptionPlain') or item.get('description')); url=item.get('applyUrl') or item.get('hostedUrl'); id=item['id']
        else: title=item['title']; location=item.get('location',''); desc=clean_html(item.get('descriptionPlain') or item.get('descriptionHtml')); url=item.get('applyUrl') or item.get('jobUrl'); id=item.get('id') or digest(url or '')
        if not url or urlparse(url).scheme!='https' or not desc: continue
        host=urlparse(url).hostname or ''
        if not any(host==x or host.endswith('.'+x) for x in ['greenhouse.io','lever.co','ashbyhq.com']): continue
        if not re.search(r'engineer|developer|software|data scientist|machine learning',title,re.I): continue
        kind='internship' if re.search(r'\bintern\b|internship|co-op',title,re.I) else 'fulltime'
        out.append(dict(id=provider+':'+slug+':'+str(id),company=board['company'],title=title,location=location,kind=kind,description=desc[:25000],requirements=skills(desc),url=url,verified=True,demo=False,pay='Not stated',pay_min=None,country=board.get('country','unknown'),timing_known=False,auth_known=False))
    return out

def rank(profile,job):
    prefs=profile['preferences']; desc=job['description']; title=job['title']; reasons=[]
    if prefs.get('kind','both') not in ('both',job['kind']): return None
    if not job['demo'] and job.get('country')!='US': return None
    if re.search(r'\b(senior|staff|principal|director|manager|lead)\b',title,re.I): return None
    if re.search(r'\b(?:[3-9]|\d{2})\+?\s+years? (?:of )?(?:professional|industry|work) experience',desc,re.I): return None
    if prefs.get('authorization')=='temporary' and re.search(r'\b(?:US|U\.S\.) citizens? only|must be (?:a )?U\.?S\.? citizen|no (?:visa )?sponsorship|security clearance required',desc,re.I): return None
    if job['kind']=='internship' and re.search(r'return(?:ing)? to school|return(?:ing)? to (?:university|college)',desc,re.I):
        grad=prefs.get('graduation',''); end=re.search(r'\b(?:summer|fall) (20\d{2})',title+' '+desc,re.I)
        if end and grad and grad <= end.group(1)+'-08': return None
        if not end: reasons.append('Return-to-school timing needs confirmation')
    loc=prefs.get('location','').strip()
    if loc and loc.lower() not in ('anywhere in the us','anywhere','united states') and loc.lower() not in job['location'].lower(): return None
    floor=prefs.get('intern_pay',0) if job['kind']=='internship' else prefs.get('annual_pay',0)
    if floor and job.get('pay_min') is not None and job['pay_min']<floor: return None
    if floor and job.get('pay_min') is None: reasons.append('Compensation not verified')
    if not job.get('timing_known'): reasons.append('Start date / academic timing not verified')
    if prefs.get('authorization')=='temporary' and not job.get('auth_known'): reasons.append('Work authorization compatibility not verified')
    if prefs.get('authorization')=='unspecified': reasons.append('Work authorization preference not confirmed')
    if reasons and not prefs.get('uncertain',False): return None
    corpus=' '.join(f['text'] for f in profile['facts']); req=job['requirements']; matched=[s for s in req if has(corpus,s)]; missing=[s for s in req if s not in matched]
    if not req or not matched: return None
    target=prefs.get('roles','software engineering').lower(); rolewords=set(re.findall(r'[a-z]{3,}',target))-{'engineering','engineer','software','developer','intern','new','grad'}
    rolebonus=5 if not rolewords or any(w in title.lower() for w in rolewords) else 0
    demonstrated=[s for s in req if any(f['section'] in ('Experience','Projects') and f['kind']!='heading' and has(f['text'],s) for f in profile['facts'])]
    score=round(55*len(matched)/len(req)+30*len(demonstrated)/len(req)+5+rolebonus-5*len(reasons)); score=max(0,min(100,score))
    if score<40: return None
    return dict(score=score,matched=matched,missing=missing,uncertainties=reasons)
