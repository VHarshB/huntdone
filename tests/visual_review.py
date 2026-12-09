"""Render and exercise HuntDone in Chromium using a real ASGI API bridge.
Run: python -m tests.visual_review [output-directory]
No remote service calls or personal information; all candidate/job data is fictional.
"""
import os, sys, tempfile, shutil
from pathlib import Path
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from huntdone.server import create_app

ORIGIN='http://127.0.0.1:8000'

def run(output):
    output.mkdir(parents=True,exist_ok=True)
    os.environ['HD_DEMO']='1';os.environ['HD_ENABLE_AI']='0';os.environ['HD_ENV']='local'
    with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(tmp,start_worker=True)) as client, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=shutil.which('chromium') or None,headless=True)
        context=browser.new_context(viewport={'width':1440,'height':1000},device_scale_factor=1,reduced_motion='reduce')
        errors=[]
        # Navigation to localhost is blocked in the restricted runner. Load the
        # actual frontend bytes into Chromium and forward API calls to TestClient.
        import base64
        web=Path(__file__).resolve().parents[1]/'web'
        css=(web/'style.css').read_text();js=(web/'app.js').read_text()
        html=(web/'index.html').read_text().replace('<link rel="stylesheet" href="/assets/style.css">','<style>'+css+'</style>').replace('<script src="/assets/app.js" defer></script>','')
        def call_api(path,method,body):
            if isinstance(body,dict) and body.get('__file__'):
                f=body['__file__'];response=client.request(method,path,files={'file':(f['name'],bytes(f['data']),f['type'])},headers={'Origin':ORIGIN})
            else:response=client.request(method,path,json=body if body is not None else None,headers={'Origin':ORIGIN})
            return {'status':response.status_code,'payload':response.json() if 'json' in response.headers.get('content-type','') else None}
        page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        page.expose_function('fixtureAPI',call_api)
        page.set_content(html)
        page.evaluate("""() => {window.fetch=async (path,opts={})=>{
            let body=null;if(opts.body instanceof FormData){let f=opts.body.get('file');body={__file__:{name:f.name,type:f.type,data:Array.from(new Uint8Array(await f.arrayBuffer()))}}}
            else if(opts.body)body=JSON.parse(opts.body);
            let r=await window.fixtureAPI(path,opts.method||'GET',body);return {ok:r.status<400,status:r.status,json:async()=>r.payload}
        }}""")
        js=js.replace('/assets/mark.svg','data:image/svg+xml;base64,'+base64.b64encode((web/'mark.svg').read_bytes()).decode())
        page.add_script_tag(content=js);page.wait_for_selector('.hero')
        def snap(name,full=True):
            page.screenshot(path=str(output/(name+'.png')),full_page=full,animations='disabled')
        def width_check(label):
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'),f'Horizontal overflow: {label}'
        snap('01_Landing_Desktop');snap('02_Hero_Desktop',False)
        page.locator('.preview-row').nth(1).click();assert page.locator('#preview-resume .resume-foot').inner_text().find('Northstar Studio')>=0
        assert page.locator('.preview-row').nth(1).get_attribute('aria-pressed')=='true'
        page.locator('.preview-row').nth(0).click()
        page.get_by_role('button',name='Sign in',exact=True).click();page.wait_for_selector('dialog[open]');snap('03_Sign_In',False)
        assert page.locator('dialog').evaluate('(d)=>d.getBoundingClientRect().width')<500
        page.get_by_role('button',name='Create an account',exact=True).click();snap('04_Sign_Up',False)
        page.get_by_role('button',name='Close dialog').click()
        for w in [320,390,768,1024,1440]:
            page.set_viewport_size({'width':w,'height':844 if w<768 else 1000});width_check('landing '+str(w))
            if w==390:snap('05_Landing_Mobile')
        page.get_by_role('button',name='Try demo',exact=True).click();page.wait_for_selector('.job');page.wait_for_function("document.querySelectorAll('.job .status').length>=3 && [...document.querySelectorAll('.job .status')].every(x=>x.textContent.includes('Tailored PDF ready'))",timeout=45000)
        snap('06_Matches_Desktop')
        # The preview is not a fake action: the browser requests the actual PDF route.
        page.get_by_role('button',name='View PDF').first.click();page.wait_for_selector('dialog[open]');assert page.get_by_text('Download PDF').is_visible()
        pdf_url=page.locator('iframe.pdf').get_attribute('src');response=client.get(pdf_url);assert response.status_code==200 and response.content.startswith(b'%PDF')
        page.get_by_role('button',name='Need changes').click();assert page.locator('#feedback').is_visible();# Native PDF embed is not available in this fixture; only control/endpoint validation.
        page.get_by_role('button',name='Close dialog').click()
        page.locator('#search').fill('Relay');assert page.locator('.job').count()==1;page.locator('#search').fill('')
        page.get_by_role('button',name='Applications',exact=True).click();page.wait_for_selector('.empty');snap('08_Applications_Empty',False)
        page.get_by_role('button',name='Matches',exact=True).click();page.get_by_role('button',name='Mark applied').first.click();page.wait_for_function("document.querySelectorAll('.job').length===2")
        page.get_by_role('button',name='Applications',exact=True).click();page.wait_for_selector('.job');assert page.locator('.job').count()==1;snap('09_Applications_Desktop',False)
        page.get_by_role('button',name='Profile',exact=True).click();page.wait_for_selector('#profile-form');snap('10_Profile_Desktop')
        # Upload a fictional plain-text resume via real multipart request.
        old=page.locator('#source').input_value();page.locator('#upload').set_input_files({'name':'example.txt','mimeType':'text/plain','buffer':old.encode()});page.wait_for_function("document.querySelector('#toast').textContent.includes('Resume extracted')");assert 'Alex Morgan' in page.locator('#source').input_value()
        for w in [320,390,768,1024,1440]:
            page.set_viewport_size({'width':w,'height':844 if w<768 else 1000});width_check('profile '+str(w))
            if w==390:snap('11_Profile_Mobile')
        page.get_by_role('button',name='Matches',exact=True).click()
        for w in [320,390,768,1024,1440]:
            page.set_viewport_size({'width':w,'height':844 if w<768 else 1000});width_check('matches '+str(w))
            if w==390:snap('12_Matches_Mobile')
        page.get_by_role('button',name='Find more matches',exact=False).click();page.wait_for_function("!document.querySelector('[data-action=discover]').disabled")
        assert page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")
        page.get_by_role('button',name='Sign out').click();page.wait_for_selector('.hero');assert page.locator('.light-core').evaluate('(el)=>getComputedStyle(el).animationName')=='none'
        page.emulate_media(reduced_motion='no-preference');assert page.locator('.light-core').evaluate('(el)=>getComputedStyle(el).animationName')=='breathing';page.locator('.product-frame').hover();page.wait_for_timeout(100);assert page.locator('.showcase-stage').evaluate("el=>el.style.getPropertyValue('--light-x')")
        assert not errors,errors
        browser.close()
        print('Visual review passed: desktop + 320/390/768/1024/1440 widths; preview selection, auth screens, real ASGI demo, PDF response and revision form, search, applied history, multipart upload, discovery, logout, reduced motion and pointer light; no page JS errors.')

if __name__=='__main__':run(Path(sys.argv[1]) if len(sys.argv)>1 else Path('visual-review'))
