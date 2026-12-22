"""Manual smoke test: opens a synthetic page and types into it using native Strands tools."""
import json,sys,threading,uuid
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from local_tools import LocalTools
page=b'''<!doctype html><title>Harness Local Automation Test</title><style>body{font:28px sans-serif;padding:60px;background:white;color:#173b1a}input,button{font:28px sans-serif;padding:12px;margin:15px}input{display:block}</style><h1>Harness synthetic test</h1><label>Browser input<input id="browser"></label><label>Desktop input<input id="desktop"></label><button id="verify" onclick="document.querySelector('#result').textContent=document.querySelector('#browser').value+' / '+document.querySelector('#desktop').value">Verify</button><p id="result"></p>'''
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(page)
 def log_message(self,*a):pass
http=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=http.serve_forever,daemon=True).start()
m=LocalTools();sid='local-smoke-test';flags={'browser':True,'computer':True}
def call(name,args):
 c=m.clients[sid][1];r=c.call_tool_sync('test-'+uuid.uuid4().hex,name,args)
 if r.get('status')=='error':raise AssertionError(str(r))
 return r
session='synthetic-local-test'
def browser(kind,**kwargs):
 args={'type':kind,**kwargs}
 if kind!='list_local_sessions':args['session_name']=session
 r=call('browser',{'browser_input':{'action':args}})
 print(kind,str(r)[:450],flush=True);return r
try:
 tools=m.tools(sid,flags);print('TOOLS',[t.tool_name for t in tools],flush=True)
 browser('init_session',description='Harmless synthetic browser and desktop verification')
 browser('navigate',url=f'http://127.0.0.1:{http.server_port}/')
 browser('type',selector='#browser',text='Browser tool passed')
 browser('click',selector='#desktop')

 r=call('use_computer',{'action':'type','app_name':'Google Chrome for Testing','text':'Desktop tool passed'});print('desktop type',r,flush=True)
 browser('evaluate',script='JSON.stringify({active:document.activeElement.id,desktop:document.querySelector("#desktop").value})')
 browser('click',selector='#verify')
 r=browser('get_text',selector='#result');assert 'Browser tool passed / Desktop tool passed' in str(r),r
 original=m.clients[sid][1];m.tools(sid,flags);assert m.clients[sid][1] is original
 browser('list_local_sessions')
 screenshot=Path('.data/diagnostics/local-tools-browser.png').resolve();screenshot.parent.mkdir(parents=True,exist_ok=True)
 browser('screenshot',path=str(screenshot))
 r=browser('evaluate',script='JSON.stringify((()=>{const r=document.querySelector("h1").getBoundingClientRect();return [Math.round(window.screenX+r.x),Math.round(window.screenY+window.outerHeight-window.innerHeight+r.y),Math.round(r.width),Math.round(r.height)]})())')
 region=json.loads(r['content'][0]['text'].split('Evaluation result: ',1)[1])
 r=call('use_computer',{'action':'analyze_screen','app_name':'Google Chrome for Testing','region':region,'send_screenshot':True})
 assert any('image' in block for block in r['content']), 'Desktop capture returned no image'
 assert 'Harness' in str([block.get('text','') for block in r['content']]), 'Desktop OCR did not read the synthetic test heading'
 print('PASS: desktop screen capture + OCR on synthetic page region.',flush=True)
 print('PASS: native Strands browser typed, native computer typed, both values read back, client reused.',flush=True)
finally:m.close();http.shutdown()
