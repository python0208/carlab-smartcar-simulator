"""Run real Chromium + SDK closed-loop checks in an isolated local data directory."""
from pathlib import Path
import argparse
import base64
import json
import os
import socket
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler

from websockets.sync.client import connect
from verify_adas import CONTROLLERS, ROOT

OPEN=build_opener(ProxyHandler({}))


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        return sock.getsockname()[1]


def request(base, route, body=None):
    from urllib.request import Request
    data=json.dumps(body).encode() if body is not None else None
    call=Request(base+route,data=data,headers={'Content-Type':'application/json'})
    with OPEN.open(call,timeout=4) as response:
        return json.load(response)


def wait(fn, seconds=25):
    until=time.monotonic()+seconds
    last=None
    while time.monotonic()<until:
        try:
            if value:=fn():
                return value
        except (OSError,ValueError) as exc:
            last=exc
        time.sleep(.2)
    raise AssertionError(f'Timed out waiting for {fn!r}: {last}')


class Browser:
    def __init__(self, ws):
        self.ws=ws
        self.sequence=0

    def call(self, method, **params):
        self.sequence+=1
        self.ws.send(json.dumps(dict(id=self.sequence, method=method, params=params)))
        while True:
            msg=json.loads(self.ws.recv(timeout=12))
            if msg.get('id')==self.sequence:
                assert 'error' not in msg, msg
                return msg['result']

    def js(self, expression):
        result=self.call('Runtime.evaluate',expression=expression,returnByValue=True,awaitPromise=True)
        assert 'exceptionDetails' not in result, result
        return result['result'].get('value')

    def click(self, selector):
        element=f'document.querySelector({json.dumps(selector)})'
        wait(lambda:self.js(f"{element}?.matches(':enabled')"))
        self.js(f'{element}.click()')

    def change(self, selector, value):
        self.js(f'(() => {{ const el=document.querySelector({json.dumps(selector)}); el.value={json.dumps(value)}; el.dispatchEvent(new Event("change")); }})()')

    def viewport(self,width,height,mobile=False):
        self.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=mobile)
        time.sleep(.35)
        assert self.js('document.documentElement.scrollWidth <= document.documentElement.clientWidth')

    def image(self,path):
        data=self.call('Page.captureScreenshot',format='png')['data']
        path.write_bytes(base64.b64decode(data))


def check(browser,base,out,subset):
    def state():
        return request(base,'/api/bootstrap')['state']

    def until(predicate,seconds=25):
        return wait(lambda:(s if predicate(s:=state()) else None),seconds)

    ready=lambda: browser.js("!document.querySelector('#run-btn')?.disabled && document.querySelector('#loading')?.hidden")
    wait(ready,45)
    browser.viewport(1366,768)
    browser.viewport(390,844,True)
    browser.viewport(1366,768)
    cases={
        'adas':[('acc_follow',0),('aeb',0),('aeb',1),('aeb',2),('lane_avoid',0)],
        'aeb':[('aeb',0),('aeb',1),('aeb',2)],
        'legacy':[('lane',0),('parking',0)],
    }[subset]
    passed=[]
    for key,variant in cases:
        if state()['experiment']!=key:
            browser.click(f'[data-experiment="{key}"]')
            until(lambda s:s['experiment']==key)
            wait(ready)
        if key=='aeb' and state()['adas']['variant']!=variant:
            browser.change('#scenario-variant',str(variant))
            until(lambda s:s['adas']['variant']==variant)
            wait(ready)
        name=f'{key}-{variant}'
        is_adas=key in CONTROLLERS
        if is_adas:
            browser.image(out/f'{name}-map.png')
            assert browser.js("document.querySelector('#tab-radar').hidden === false")
        example=f'{key}_reference'
        expected=request(base,f'/api/examples/{example}')['code']
        browser.change('#example-select',example)
        browser.click('#load-example')
        wait(ready)
        assert request(base,'/api/bootstrap')['code'].strip()==expected.strip()
        browser.click('#run-btn')
        if is_adas:
            running=until(lambda s:(s['adas']['radar']['sample'] or {}).get('frame_id',0)>=6 and s['devices']['front']['frames']>=4)
            if key=='lane_avoid':
                assert len(running['adas']['markers'])==6
            with OPEN.open(base+'/api/frame/front',timeout=4) as image:
                content=image.read()
                assert content.startswith(bytes.fromhex('89504e470d0a1a0a'))
                if key=='acc_follow':
                    (out/'acc-front.png').write_bytes(content)
            if key=='acc_follow':
                browser.click('#tab-radar')
                browser.js("document.querySelector('#panel-radar').scrollIntoView({block:'center'})")
                browser.image(out/'acc-radar.png')
                browser.click('#pause-btn')
                frozen=until(lambda s:s['result']=='paused')
                time.sleep(.8)
                snap=state()
                assert frozen['time']==snap['time'] and frozen['adas']['actors']==snap['adas']['actors']
                assert frozen['adas']['radar']['sample']==snap['adas']['radar']['sample']
                browser.click('#resume-btn')
                fresh=until(lambda s:s['result']=='running' and (s['adas']['radar']['sample'] or {}).get('frame_id',0)>frozen['adas']['radar']['sample']['frame_id'])
                assert fresh['adas']['radar']['sample']['time']>frozen['time']
                assert fresh['devices']['front']['frames']>frozen['devices']['front']['frames']
                browser.js("scrollTo(0,0)")
                turning=until(lambda s:abs(s['car']['yaw'])>.50 and abs(s['car']['steering_rad'])>.06,40)
                assert turning['control']['source_radar_frame_id'] is not None
                assert turning['adas']['actors'][0]['yaw']>.5
                browser.image(out/'acc-bend.png')
        final=until(lambda s:s['result'] in ('success','collision','failed','disconnected','error','stopped'),360)
        assert final['result']=='success', final
        report=request(base,'/api/experiments/latest-report')
        assert report['experiment']==key and report['result']=='success', report
        if key=='aeb' and variant<2:
            assert report['adas']['metrics']['brake_radar_frame_id'] and report['adas']['metrics']['stop_margin_m']>=.15
        if key=='aeb':
            label='已通过' if variant==2 else '已停稳'
            wait(lambda:browser.js(f"document.getElementById('progress').textContent === {json.dumps(label)}"))
        if key=='acc_follow':
            assert report['adas']['metrics']['lap_fraction']==1.0
        if key=='lane_avoid':
            assert report['adas']['metrics']['obstacles_cleared']==3 and report['metrics']['laps']==1
        browser.image(out/f'{name}-result.png')
        (out/f'{name}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(f'{name}: {report["result"]} in {report["elapsed_sim_s"]:.2f} s',flush=True)
        passed.append(name)
    return passed


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    default=Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Google/Chrome/Application/chrome.exe'
    parser.add_argument('--chrome',type=Path,default=default)
    parser.add_argument('--subset',choices=('adas','aeb','legacy'),default='adas')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--frontend-dist',type=Path)
    args=parser.parse_args()
    out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=True)
    data=out/'data'
    data.mkdir(exist_ok=True)
    app_port,debug_port=free_port(),free_port()
    base=f'http://127.0.0.1:{app_port}'
    debug=f'http://127.0.0.1:{debug_port}'
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    bootstrap=f"import app,uvicorn; from pathlib import Path; app.DATA=Path({str(data)!r});"
    if args.frontend_dist:
        bootstrap+=(' from starlette.staticfiles import StaticFiles;'
                    ' next(route for route in app.app.routes if route.name=="frontend").app='
                    f'StaticFiles(directory={str(args.frontend_dist.resolve())!r},html=True);')
    bootstrap+=f" uvicorn.run(app.app,host='127.0.0.1',port={app_port},log_level='warning')"
    launch_env={**os.environ,'PYTHONPATH':str(ROOT/'backend'),'PYTHONUTF8':'1'}
    with (out/'server.log').open('w',encoding='utf-8') as server_log, (out/'chrome.log').open('w',encoding='utf-8') as chrome_log:
        server=subprocess.Popen([sys.executable,'-c',bootstrap],cwd=ROOT,env=launch_env,stdout=server_log,
                                stderr=subprocess.STDOUT,creationflags=flags)
        chrome=None
        try:
            wait(lambda: request(base,'/api/health'))
            chrome=subprocess.Popen([str(args.chrome),'--headless=new',f'--remote-debugging-port={debug_port}',
                f'--user-data-dir={out/"chrome-profile"}','--no-first-run','--disable-background-networking',
                '--disable-component-update','--disable-sync','--disable-background-timer-throttling',
                '--enable-unsafe-swiftshader','--window-size=1366,768',base],
                stdout=chrome_log,stderr=subprocess.STDOUT,creationflags=flags)
            target=wait(lambda:next((p['webSocketDebuggerUrl'] for p in request(debug,'/json/list') if p.get('url','').startswith(base)),None))
            with connect(target,max_size=12*1024*1024) as ws:
                print('PASS',*check(Browser(ws),base,out,args.subset))
        finally:
            for process in (chrome,server):
                if process and process.poll() is None:
                    process.terminate()
                    process.wait(timeout=8)


if __name__=='__main__':
    main()
