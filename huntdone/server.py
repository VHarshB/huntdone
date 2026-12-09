import os,time,threading,io,csv,json,logging
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI,Request,HTTPException,UploadFile,File
from fastapi.responses import FileResponse,JSONResponse,StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from .store import Store
from .resume import extract_file,parse_profile,SAMPLE,MAX_FILE
from .catalog import approved_boards,fetch_board
from . import commercial,security
from .scheduler import tick

WEB=Path(__file__).resolve().parent.parent/'web'
class Credentials(BaseModel): email:str=Field(max_length=254);password:str=Field(max_length=256)
class EmailAction(BaseModel): email:str=Field(max_length=254);kind:str
class CodeAction(BaseModel): token:str=Field(max_length=200);kind:str;password:str|None=Field(default=None,max_length=256)
class Preferences(BaseModel):
    roles:str=Field(default='Software engineering',max_length=200);kind:str='both';location:str=Field(default='Anywhere in the US',max_length=100);graduation:str=Field(default='',max_length=7);authorization:str='unspecified';uncertain:bool=False;intern_pay:float=Field(default=0,ge=0,le=1000);annual_pay:float=Field(default=0,ge=0,le=1000000);ai_consent:bool=False
class ProfileInput(BaseModel): text:str=Field(max_length=40000);preferences:Preferences
class RequestJobs(BaseModel): count:int=Field(default=10,ge=1,le=10)
class Revision(BaseModel): feedback:str=Field(default='',max_length=1500)

def create_app(root=None,start_worker=True):
    origin=os.getenv('HD_ORIGIN','http://127.0.0.1:8000');security.validate_config(origin);store=Store(root or os.getenv('HD_DATA','var')); demo=os.getenv('HD_DEMO','1')=='1';stop=threading.Event()
    start_worker=start_worker and not security.production()
    if demo:store.seed()
    def loop():
        while not stop.is_set():
            try: worked=store.work_once()
            except Exception: logging.exception('Worker loop failed');worked=False
            if not worked:stop.wait(.8)
    @asynccontextmanager
    async def lifespan(app):
        t=threading.Thread(target=loop,daemon=True) if start_worker else None
        if t:t.start()
        yield
        stop.set()
        if t:t.join(timeout=3)
    app=FastAPI(title='HuntDone',docs_url=None,redoc_url=None,lifespan=lifespan);app.state.store=store
    @app.middleware('http')
    async def guard(request,call_next):
        if request.method not in ('GET','HEAD','OPTIONS') and request.url.path!='/api/webhooks/stripe' and request.headers.get('origin')!=origin: return JSONResponse({'detail':'Invalid request origin'},403)
        if request.method not in ('GET','HEAD','OPTIONS'):
            try: size=int(request.headers.get('content-length','0'))
            except ValueError:return JSONResponse({'detail':'Invalid content length'},400)
            if size>6*1024*1024:return JSONResponse({'detail':'Request too large'},413)
        response=await call_next(request);
        if security.production():response.headers['Strict-Transport-Security']='max-age=31536000'
        response.headers['X-Content-Type-Options']='nosniff';response.headers['Referrer-Policy']='no-referrer';response.headers['X-Frame-Options']='SAMEORIGIN';response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'";response.headers['Cache-Control']='no-store';return response
    @app.exception_handler(ValueError)
    async def value_error(request,exc):return JSONResponse({'detail':str(exc)},400)
    def uid(request):
        result=store.uid(request.cookies.get('hd_session'))
        if not result or (security.production() and not security.verified(store,result)):raise HTTPException(401,'Sign in first')
        return result
    def sign_response(u):
        response=JSONResponse({'ok':True});response.set_cookie('hd_session',store.session(u),httponly=True,samesite='lax',secure=origin.startswith('https'),max_age=7*86400,path='/');return response
    def throttle(request,scope,limit=10,seconds=900):
        if security.production() and not security.rate(store,scope+':'+str(request.client.host if request.client else 'unknown'),limit,seconds):raise HTTPException(429,'Too many requests; try later')
    @app.post('/api/signup')
    def signup(request:Request,body:Credentials):
        throttle(request,'signup',5);u=store.create_user(body.email,body.password)
        if security.production():
            try:security.issue(store,body.email,'verify')
            except Exception:logging.warning('Verification email failed')
            return {'ok':True,'verification_required':True}
        return sign_response(u)
    @app.post('/api/login')
    def login(request:Request,body:Credentials):
        throttle(request,'login');u=store.login(body.email,body.password)
        if security.production() and not security.verified(store,u):raise HTTPException(403,'Verify your email first')
        return sign_response(u)
    @app.post('/api/auth/request')
    def request_code(request:Request,body:EmailAction):
        if not security.production():raise HTTPException(404)
        throttle(request,'code',5)
        if body.kind not in ('verify','reset'):raise ValueError('Invalid request')
        try:security.issue(store,body.email,body.kind)
        except Exception:logging.warning('Account email failed')
        return {'ok':True}
    @app.post('/api/auth/confirm')
    def confirm_code(request:Request,body:CodeAction):
        if not security.production():raise HTTPException(404)
        throttle(request,'confirm')
        if body.kind not in ('verify','reset'):raise ValueError('Invalid request')
        security.consume(store,body.token,body.kind,body.password);return {'ok':True}
    @app.post('/api/checkout')
    def start_checkout(request:Request):
        throttle(request,'checkout');return {'url':commercial.checkout(store,uid(request),origin)}
    @app.post('/api/webhooks/stripe')
    async def stripe_webhook(request:Request):
        if not commercial.enabled():raise HTTPException(404)
        raw=await request.body()
        if len(raw)>1024*1024:raise HTTPException(413)
        event=commercial.verify_event(raw,request.headers.get('stripe-signature',''),os.getenv('STRIPE_WEBHOOK_SECRET',''))
        key=commercial.check_launch();return {'result':commercial.fulfill(store,event,key.startswith('sk_live_'))}
    @app.get('/healthz')
    def health():
        with store.tx() as c:c.execute('SELECT 1').fetchone()
        return {'ok':True}
    @app.post('/api/logout')
    def logout(request:Request):
        from .catalog import digest
        with store.tx() as c:c.execute('DELETE FROM sessions WHERE token=?',(digest(request.cookies.get('hd_session','')),))
        response=JSONResponse({'ok':True});response.delete_cookie('hd_session');return response
    @app.post('/api/demo')
    def demo_login():
        if not demo:raise HTTPException(404)
        import uuid
        u=store.create_user(uuid.uuid4().hex+'@demo.invalid',uuid.uuid4().hex);store.save_profile(u,SAMPLE,Preferences(authorization='unrestricted').model_dump());store.activate_demo(u);store.discover(u,3);return sign_response(u)
    @app.get('/api/config')
    def config():return {'demo':demo,'ai':os.getenv('HD_ENABLE_AI')=='1','checkout':commercial.enabled(),'production':security.production()}
    @app.get('/api/state')
    def state(request:Request):return store.state(uid(request))
    @app.post('/api/profile/extract')
    async def extract(request:Request,file:UploadFile=File(...)):
        u=uid(request);throttle(request,'upload',20);data=await file.read(MAX_FILE+1)
        try: text=extract_file(data,file.filename or '');return {'text':text,'profile':parse_profile(text)}
        except Exception as e:raise ValueError(str(e) if isinstance(e,ValueError) else 'Unable to read that resume. Paste the text instead.')
    @app.put('/api/profile')
    def profile(request:Request,body:ProfileInput):
        if body.preferences.kind not in ('both','internship','fulltime') or body.preferences.authorization not in ('unspecified','temporary','unrestricted'):raise ValueError('Invalid preference')
        if security.production() and os.getenv('HD_ENABLE_AI')=='1' and not body.preferences.ai_consent:raise ValueError('Confirm AI processing consent before saving')
        return store.save_profile(uid(request),body.text,body.preferences.model_dump())
    @app.post('/api/sprint/demo')
    def sprint(request:Request):
        if not demo:raise HTTPException(404)
        u=uid(request);store.activate_demo(u);return {'ok':True}
    @app.post('/api/discover')
    def discover(request:Request,body:RequestJobs):return {'new':len(store.discover(uid(request),body.count))}
    @app.post('/api/matches/{mid}/prepare')
    def prepare(request:Request,mid:str,body:Revision):store.enqueue(uid(request),mid,body.feedback);return {'ok':True}
    @app.post('/api/matches/{mid}/{action}')
    def action(request:Request,mid:str,action:str):store.action(uid(request),mid,action);return {'ok':True}
    @app.get('/api/pdf/{mid}')
    def pdf(request:Request,mid:str,download:bool=False):
        u=uid(request)
        with store.tx() as c:r=c.execute('SELECT artifact FROM matches WHERE id=? AND uid=?',(mid,u)).fetchone()
        if not r or not r['artifact']:raise HTTPException(404,'PDF not found')
        a=json.loads(r['artifact']);path=Path(a['path']);root=(store.root/'pdf'/u).resolve()
        if not path.is_file() or not path.resolve().is_relative_to(root):raise HTTPException(404,'PDF not found')
        import hashlib
        if hashlib.sha256(path.read_bytes()).hexdigest()!=a['sha256']:raise HTTPException(409,'PDF integrity check failed')
        return FileResponse(path,media_type='application/pdf',filename=a['filename'],content_disposition_type='attachment' if download else 'inline')
    @app.get('/api/export')
    def export(request:Request):
        rows=store.state(uid(request))['matches'];buf=io.StringIO();w=csv.writer(buf);w.writerow(['Company','Role','Location','Status','Applied date','Employer URL']);safe=lambda x:"'"+str(x) if str(x).startswith(('=','+','-','@','\t','\r')) else str(x or '')
        for m in rows:
            if m['state']=='applied':w.writerow([safe(m['job'][k]) for k in ('company','title','location')]+['Applied',time.strftime('%Y-%m-%d',time.gmtime(m['applied'])),safe(m['job']['url'])])
        return StreamingResponse(iter([buf.getvalue()]),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="huntdone_applications.csv"'})
    @app.delete('/api/account')
    def delete(request:Request):
        u=uid(request)
        with store.tx() as c:
            if c.execute("SELECT 1 FROM orders WHERE uid=? AND state='pending'",(u,)).fetchone():raise ValueError('Finish or expire pending checkout before deletion')
            c.execute("UPDATE orders SET uid='deleted:'||id WHERE uid=?",(u,))
            for table,col in [('tasks','uid'),('matches','uid'),('applications','uid'),('profiles','uid'),('sprints','uid'),('sessions','uid'),('ai_calls','uid'),('auth_tokens','uid'),('verified_users','uid'),('deliveries','uid'),('credits','uid'),('credit_events','uid'),('users','id')]:c.execute(f'DELETE FROM {table} WHERE {col}=?',(u,))
        import shutil;shutil.rmtree(store.root/'pdf'/u,ignore_errors=True)
        response=JSONResponse({'ok':True});response.delete_cookie('hd_session');return response
    @app.get('/')
    def home():return FileResponse(WEB/'index.html')
    app.mount('/assets',StaticFiles(directory=WEB),name='assets')
    return app

app=create_app()
