"""Real Chromium UI against the actual ASGI API via intercepted HTTP in restricted runners."""
import tempfile,time
from pathlib import Path
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from huntdone.server import create_app

def run(output):
    with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(tmp,start_worker=True),headers={'Origin':'http://127.0.0.1:8000'}) as client, sync_playwright() as p:
        import shutil
        browser=p.chromium.launch(executable_path=shutil.which('chromium') or None,headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        def call_api(path,method,body):
            response=client.request(method,path,json=body if body is not None else None)
            return {'status':response.status_code,'payload':response.json() if 'json' in response.headers.get('content-type','') else None}
        page.expose_function('fixtureAPI',call_api)
        web=Path(__file__).resolve().parents[1]/'web'
        css=(web/'style.css').read_text(); js=(web/'app.js').read_text()
        html=(web/'index.html').read_text().replace('<link rel="stylesheet" href="/assets/style.css">','<style>'+css+'</style>').replace('<script src="/assets/app.js" defer></script>','')
        page.set_content(html);page.evaluate("() => {window.fetch=async (path,opts={})=>{let r=await window.fixtureAPI(path,opts.method||'GET',opts.body?JSON.parse(opts.body):null);return {ok:r.status<400,status:r.status,json:async()=>r.payload}}}")
        import base64
        js=js.replace('/assets/mark.svg','data:image/svg+xml;base64,'+base64.b64encode((web/'mark.svg').read_bytes()).decode())
        page.add_script_tag(content=js);page.wait_for_selector('.hero');page.screenshot(path=str(output/'HuntDone_Landing.png'),full_page=True,animations='disabled');page.get_by_role('button',name='Try demo',exact=True).click();page.wait_for_selector('.job');page.wait_for_function("document.querySelectorAll('.job .status').length>=3 && [...document.querySelectorAll('.job .status')].every(x=>x.textContent.includes('Tailored PDF ready'))",timeout=30000);page.screenshot(path=str(output/'HuntDone_Workspace.png'),full_page=True);page.get_by_role('button',name='View PDF').first.click();page.wait_for_selector('dialog[open]');assert page.get_by_text('Download PDF').is_visible();page.get_by_role('button',name='Close dialog').click();page.get_by_role('button',name='Mark applied').first.click();page.get_by_role('button',name='Applications',exact=True).click();page.wait_for_selector('.job');assert page.locator('.job').count()==1;assert len([m for m in client.get('/api/state').json()['matches'] if m['state']=='applied'])==1
        page.set_viewport_size({'width':390,'height':844});page.get_by_role('button',name='Matches',exact=True).click();page.screenshot(path=str(output/'HuntDone_Mobile.png'),full_page=True);assert page.evaluate('document.documentElement.scrollWidth<=innerWidth');assert not errors,errors;browser.close();print('Browser UI: landing, demo, actual API queue, PDF dialog controls, applied history, mobile width passed (offline fixture)')
if __name__=='__main__':run(Path('/mnt/data'))
