"""Live integration comparison: same student image controller, different speed/grip.
Requires a connected browser rendering this staged application's scene.
"""
import json,re,time,urllib.request,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE='http://127.0.0.1:8769'
def get(path):return json.load(urllib.request.urlopen(BASE+path,timeout=5))
def post(path,data):
    request=urllib.request.Request(BASE+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
    return json.load(urllib.request.urlopen(request,timeout=10))
parser=argparse.ArgumentParser();parser.add_argument('--source',default=str(ROOT/'.smartcar-data'/'speed-comparison-source.py'));args=parser.parse_args()
source=Path(args.source).read_text(encoding='utf-8-sig')
results=[]
for name,speed,friction,duration in [('slow',.4,.65,100),('fast',2.,.65,40),('low_grip',2.,.20,40),('over_limit',6.,.65,6)]:
    post('/api/action',{'type':'stop'})
    post('/api/physics',{'max_speed_mps':3.,'friction':friction})
    code=re.sub(r'^SPEED\s*=.*$',f'SPEED = {speed}',source,flags=re.MULTILINE)
    post('/api/action',{'type':'run','code':code})
    samples=[]; deadline=time.monotonic()+duration+10
    while time.monotonic()<deadline:
        s=get('/api/bootstrap')['state']
        samples.append({'time':s['time'],'speed':s['car']['speed_mps'],'error':s['metrics']['lane_error_m'],'physics':s['physics']['telemetry'],'control':s['control']})
        if s['result'] in ('collision','success','stopped','disconnected') or s['time']>=duration or s['metrics']['laps']>=1:break
        time.sleep(.1)
    trace=get('/api/control-trace')
    item={'scenario':name,'requested_speed':speed,'friction':friction,'state':s,'samples':samples,'trace':trace,
          'observed_max_speed':max(abs(x['speed']) for x in samples),'observed_max_error':max(abs(x['error']) for x in samples)}
    results.append(item)
    (ROOT/'docs/evidence/v1.2-speed-comparison.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'scenario':name,'time':s['time'],'result':s['result'],'max_speed':item['observed_max_speed'],'max_error':item['observed_max_error'],'departures':s['metrics']['departures'],'laps':s['metrics']['laps']},ensure_ascii=False),flush=True)
post('/api/action',{'type':'stop'})
