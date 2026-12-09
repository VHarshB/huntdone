import re, hashlib, html, json, os
from .source_policy import get_items, job_country, posting_url, compensation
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
    data=json.loads(os.getenv('HD_APPROVED_BOARDS') or '[]')
    if not isinstance(data,list) or len(data)>100: raise ValueError('Invalid board config')
    seen=set()
    for board in data:
        if not isinstance(board,dict) or board.get('provider') not in ('greenhouse','lever','ashby') or not isinstance(board.get('slug'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',board['slug']) or not isinstance(board.get('company'),str) or not board['company'].strip():
            raise ValueError('Invalid approved board entry')
        key=(board['provider'],board['slug'].casefold())
        if key in seen: raise ValueError('Duplicate approved board entry')
        seen.add(key)
    return data

def fetch_board(board):
    # Admin-defined boards only; no arbitrary user URL fetching.
    provider,slug=board['provider'],board['slug']
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',slug): raise ValueError('Invalid board slug')
    urls={'greenhouse':f'https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true','lever':f'https://api.lever.co/v0/postings/{slug}?mode=json','ashby':f'https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true'}
    if provider not in urls: raise ValueError('Unsupported provider')
    items=get_items(provider,urls[provider]); out=[]; seen=set()
    for item in items:
        if provider=='greenhouse':
            if item.get('internal_job_id') is None and 'internal_job_id' in item: continue
            title=item.get('title'); location=(item.get('location') or {}).get('name',''); desc=clean_html(item.get('content')); url=item.get('absolute_url'); id=item.get('id'); explicit=None; commitment=''
        elif provider=='lever':
            categories=item.get('categories') or {}; title=item.get('text'); location=categories.get('location',''); url=item.get('applyUrl') or item.get('hostedUrl'); id=item.get('id'); explicit=item.get('country'); commitment=categories.get('commitment','')
            chunks=[item.get('descriptionPlain') or item.get('description'), item.get('additionalPlain') or item.get('additional')]
            for group in item.get('lists') or []:
                if isinstance(group,dict): chunks.extend([group.get('text'),group.get('content')])
            desc=clean_html(' '.join(str(x) for x in chunks if x))
        else:
            if item.get('isListed') is not True: continue
            title=item.get('title'); location=item.get('location',''); desc=clean_html(item.get('descriptionPlain') or item.get('descriptionHtml')); url=item.get('applyUrl') or item.get('jobUrl'); id=item.get('id'); explicit=((item.get('address') or {}).get('postalAddress') or {}).get('addressCountry'); commitment=item.get('employmentType','')
            # Ashby's public response does not always include an ID; use its posting path.
            if not id and isinstance(url,str):
                from urllib.parse import urlsplit
                id=urlsplit(url).path.rstrip('/').removesuffix('/apply').rsplit('/',1)[-1]
        if not isinstance(title,str) or not title.strip() or not id or not desc: continue
        url=posting_url(provider,slug,url,id)
        if not url or not re.search(r'engineer|developer|software|data scientist|machine learning',title,re.I): continue
        commitment=re.sub(r'[^a-z]','',str(commitment).lower())
        if commitment in ('contract','contractor','temporary','parttime') and not re.search(r'\bintern\b|internship|co-op',title,re.I): continue
        kind='internship' if commitment in ('intern','internship','coop') or re.search(r'\bintern\b|internship|co-op',title,re.I) else 'fulltime'
        country=job_country(explicit,location); pay,pay_min=compensation(provider,item,kind)
        key=provider+':'+slug+':'+str(id)
        if key in seen: raise ValueError('Duplicate posting identity in snapshot')
        seen.add(key)
        out.append(dict(id=key,company=board['company'],title=title,location=location,kind=kind,description=desc[:25000],requirements=skills(desc),url=url,verified=True,verification_kind='listed_on_employer_board',demo=False,pay=pay,pay_min=pay_min,country=country,workplace_type=item.get('workplaceType') or 'unknown',timing_known=False,auth_known=False))
    return out

def rank(profile,job):
    prefs=profile['preferences']; desc=job['description']; title=job['title']; reasons=[]
    if prefs.get('kind','both') not in ('both',job['kind']): return None
    if not job['demo'] and job.get('country')!='US': return None
    if re.search(r'\b(senior|staff|principal|director|manager|lead)\b',title,re.I): return None
    if re.search(r'\b(?:[3-9]|\d{2})\+?\s+years? (?:of )?(?:professional|industry|work) experience',desc,re.I): return None
    if re.search(r'\b(?:US|U\.S\.) citizens? only|must be (?:a )?U\.?S\.? citizen|security clearance required|(?:active|current) security clearance',desc,re.I):
        if prefs.get('authorization')=='temporary': return None
        reasons.append('Citizenship or clearance requirement needs confirmation')
    if prefs.get('authorization')=='temporary':
        if re.search(r'\b(?:no|cannot accept|does not accept|not eligible for)\s+(?:F-1\s+)?(?:CPT|OPT)\b|\b(?:CPT|OPT)\s+(?:not accepted|not supported|ineligible)\b',desc,re.I): return None
        if re.search(r'\bno (?:visa )?sponsorship|\b(?:cannot|will not|does not) (?:provide |offer )?(?:visa )?sponsor',desc,re.I):
            reasons.append('Employer restricts sponsorship; temporary authorization compatibility needs confirmation')
    if job['kind']=='internship' and re.search(r'return(?:ing)? to school|return(?:ing)? to (?:university|college)',desc,re.I):
        grad=prefs.get('graduation',''); end=re.search(r'\b(spring|summer|fall) (20\d{2})',title+' '+desc,re.I)
        if end and re.fullmatch(r'20\d{2}-(?:0[1-9]|1[0-2])',grad):
            if grad <= end.group(2)+'-'+{'spring':'05','summer':'08','fall':'12'}[end.group(1).lower()]: return None
        else: reasons.append('Return-to-school timing needs confirmation')
    loc=prefs.get('location','').strip()
    if loc.lower() in ('remote','remote only'):
        if job.get('workplace_type','').lower()!='remote' and not (job['demo'] and job['location'].lower().startswith('remote')): return None
    elif loc and loc.lower() not in ('anywhere in the us','anywhere','united states') and loc.lower() not in job['location'].lower(): return None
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
