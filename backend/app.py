"""Local-only CARLAB runtime. One controller, one student process, one authoritative world."""
import asyncio
from collections import deque, OrderedDict
from contextlib import asynccontextmanager
import json, math, os, secrets, sys, time, hashlib
from pathlib import Path
from urllib.parse import urlparse
import cv2
import numpy as np
import psutil
from fastapi import FastAPI, WebSocket, Request, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from smartcar_sim.scoring import RULES
from smartcar_sim.model import Simulation
from smartcar_sim.protocol import pack, unpack

ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/'.smartcar-data'
DATA.mkdir(exist_ok=True)
sim=Simulation()
epoch=secrets.token_hex(8)
ui=None
worker=None
process=None
run_token=''
frame_counter=0
frames=OrderedDict()
history=OrderedDict()
latencies=deque(maxlen=300)
pending_latency_start=None
last_ui_ping=0.
logs=deque(maxlen=150)
sonar_enabled={name:True for name in ('front','rear','left','right')}
latest_pipeline=None
last_processed_frame=None
code_hash=''
cached_ranges=[]
last_pipeline_drop_log=0.
last_limit_notice=()
last_limit_notice_time=0.
devices={name:{'enabled':False,'status':'off','width':320,'height':240,'fps':15,'fov':70.,'pitch':18.,'height_m':.18,'noise':0.,'frames':0,'last_frame_at':0.} for name in ('front','rear')}

async def send(ws,payload):
    if ws:
        try:
            if isinstance(payload,bytes): await ws.send_bytes(payload)
            else: await ws.send_json(payload)
        except Exception: pass

def snapshot():
    s=sim.state(); s['ranges']=sonar_readings(); s['ultrasonic_devices']={n:{'enabled':v} for n,v in sonar_enabled.items()}; s['code_sha256']=code_hash; s['epoch']=epoch; s['devices']=devices; s['program_running']=process is not None and process.returncode is None
    s['latency_p95_ms']=round(float(np.percentile(latencies,95)),1) if latencies else None
    return s

def sonar_readings():
    return [{**r,'enabled':sonar_enabled[r['sensor']],'valid':r['valid'] and sonar_enabled[r['sensor']], 'distance_m':r['distance_m'] if sonar_enabled[r['sensor']] else None} for r in sim.ranges()]

async def log(message,level='info'):
    item={'type':'log','message':str(message)[:4000],'level':level,'time':round(sim.time,2)}
    logs.append(item); await send(ui,item)

async def stop_program(reason=None):
    global process,worker,run_token
    p=process; process=None; run_token=''
    sim.stop()
    for device in devices.values(): device.update(enabled=False,status='off')
    if worker:
        try: await worker.close()
        except Exception: pass
        worker=None
    if p and p.returncode is None:
        try:
            parent=psutil.Process(p.pid)
            for child in parent.children(recursive=True):
                try: child.kill()
                except psutil.NoSuchProcess: pass
            p.kill(); await asyncio.wait_for(p.wait(),3)
        except (ProcessLookupError,psutil.NoSuchProcess,asyncio.TimeoutError): pass
    if reason: await log(reason)

async def reset(experiment=None,variant=None,restore_devices=False):
    global epoch,frame_counter,latest_pipeline,last_processed_frame,pending_latency_start
    await stop_program()
    sim.reset(experiment or sim.experiment,sim.start_variant if variant is None else variant)
    epoch=secrets.token_hex(8); frame_counter=0; frames.clear(); history.clear(); latencies.clear(); latest_pipeline=None; last_processed_frame=None; pending_latency_start=None
    sonar_enabled.update({n:True for n in sonar_enabled})
    for d in devices.values():
        d.update(frames=0,last_frame_at=0.)
        if restore_devices: d.update(width=320,height=240,fps=15,fov=70.,pitch=18.,height_m=.18,noise=0.)
    await log('实验已重置，设备关闭，等待运行代码。')
    await send(ui,{'type':'state','state':snapshot()})

def set_device(name,enabled):
    if name not in devices: raise ValueError('摄像头名称为 front 或 rear')
    if not isinstance(enabled,bool): raise ValueError('enabled 必须为布尔值')
    devices[name].update(enabled=enabled,status='starting' if enabled else 'off',last_frame_at=time.monotonic())
    if not enabled:
        for key in list(frames):
            if frames[key][0]['camera']==name: del frames[key]
    return {'camera':name,**devices[name]}

def configure_device(name,settings):
    if name not in devices: raise ValueError('未知摄像头')
    limits={'width':(160,640),'height':(120,480),'fps':(1,20),'fov':(35,110),'pitch':(0,60),'height_m':(.10,.5),'noise':(0,30)}
    converted={}
    for key,value in settings.items():
        if key not in limits: raise ValueError('不支持的参数：'+key)
        value=float(value)
        if not math.isfinite(value) or not limits[key][0]<=value<=limits[key][1]: raise ValueError(f'{key} 超出允许范围 {limits[key]}')
        converted[key]=int(value) if key in ('width','height','fps') else value
    devices[name].update(converted)
    return {'camera':name,**devices[name]}

async def read_output(p):
    global process
    try:
        while True:
            line=await p.stdout.readline()
            if not line: break
            await log(line.decode('utf-8',errors='replace').rstrip())
        code=await p.wait()
        if process is p:
            await stop_program()
            if sim.result not in ('success','collision'): sim.result='stopped'
            await log(f'程序已退出（退出码 {code}）','error' if code else 'info')
    except Exception as exc: await log(f'程序输出异常：{exc}','error')

async def run_code(code,port):
    global process,run_token,code_hash
    if len(code)>200000: raise ValueError('代码过长')
    compile(code,'student.py','exec')
    code_hash=hashlib.sha256(code.encode('utf-8')).hexdigest()
    await reset()
    (DATA/f'{sim.experiment}.py').write_text(code,encoding='utf-8')
    code_path=DATA/'student.py'; code_path.write_text(code,encoding='utf-8')
    run_token=secrets.token_urlsafe(32)
    env=os.environ.copy(); env.update(PYTHONPATH=str(ROOT/'backend'),PYTHONUTF8='1',PYTHONUNBUFFERED='1',SMARTCAR_URL=f'ws://127.0.0.1:{port}/ws/worker?token={run_token}')
    process=await asyncio.create_subprocess_exec(sys.executable,'-u',str(code_path),cwd=DATA,env=env,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT,limit=262144)
    asyncio.create_task(read_output(process))
    sim.running=True; sim.result='running'
    await log('Python 程序已启动。控制指令单位：米/秒、弧度。')

async def loop():
    global pending_latency_start
    next_step=time.monotonic()
    while True:
        next_step+=.02
        await asyncio.sleep(max(0,next_step-time.monotonic()))
        if time.monotonic()-next_step>.2: next_step=time.monotonic()
        if sim.running and ui and time.monotonic()-last_ui_ping>3:
            await stop_program('仿真窗口失去连接，已停车并关闭设备。'); sim.result='disconnected'
        was_running=sim.running
        sim.step()
        if sim.running and sim.experiment=='lane': sim.score.episode('camera_off',not devices['front']['enabled'] and abs(sim.car.speed_mps)>.05,sim.time)
        if pending_latency_start is not None:
            latencies.append((time.monotonic()-pending_latency_start)*1000)
            pending_latency_start=None
        history[sim.tick]=time.monotonic()
        while len(history)>200: history.popitem(last=False)
        if was_running and not sim.running and sim.result in ('success','collision'):
            result=sim.result
            await stop_program('任务完成：'+('实验成功' if result=='success' else '检测到碰撞，请重置后再试'))
            (DATA/'last-result.json').write_text(json.dumps(snapshot(),ensure_ascii=False,indent=2),encoding='utf-8')
        if devices:
            for d in devices.values():
                if d['enabled'] and time.monotonic()-d['last_frame_at']>3: d['status']='waiting'
        if sim.tick%2==0 or not sim.running:
            await send(ui,{'type':'state','state':snapshot()})
            if worker:
                await send(worker,{'type':'clock','time':sim.time})
                await send(worker,{'type':'topic','topic':'/vehicle/dynamics','message':sim.physics.telemetry()})
                await send(worker,{'type':'topic','topic':'/vehicle/state','message':{**vars(sim.car),'time':sim.time,'goal':sim.state()['goal']}})
                if sim.tick%5==0: await send(worker,{'type':'topic','topic':'/ultrasonic/ranges','message':[r for r in sonar_readings() if r['enabled']]})

@asynccontextmanager
async def lifespan(app):
    task=asyncio.create_task(loop())
    yield
    task.cancel(); await stop_program()

app=FastAPI(title='CARLAB local runtime',lifespan=lifespan)

@app.middleware('http')
async def local_only(request:Request,call_next):
    host=request.headers.get('host','').split(':')[0]
    if host not in ('127.0.0.1','localhost','testserver'): return __import__('starlette.responses',fromlist=['JSONResponse']).JSONResponse({'error':'仅允许本机访问'},403)
    origin=request.headers.get('origin')
    if origin and urlparse(origin).netloc!=request.headers.get('host'): return __import__('starlette.responses',fromlist=['JSONResponse']).JSONResponse({'error':'禁止跨站请求'},403)
    return await call_next(request)

@app.get('/api/health')
async def health(): return {'application':'carlab','version':'1.3.1'}

@app.post('/api/shutdown')
async def shutdown(request:Request):
    callback=getattr(request.app.state,'request_shutdown',None)
    if callback: callback()
    return {'ok':True}

@app.get('/api/control-trace')
async def control_trace(): return {'physics':sim.state()['physics'],'code_sha256':code_hash,'commands':list(sim.command_trace),'control':sim.state()['control'],'explanation':'车辆只根据被接受的速度/转角积分运动；地图路线只用于评价。'}

@app.get('/api/physics')
async def physics_config(): return sim.state()['physics']

@app.post('/api/physics')
async def physics_configure(request:Request):
    try:
        body=await request.json()
        if not isinstance(body,dict): raise ValueError('车辆参数必须为对象')
        sim.configure_physics(body)
        return sim.state()['physics']
    except (ValueError,TypeError) as exc: raise HTTPException(400,detail=str(exc))

@app.get('/api/vision-source')
async def vision_source(): return Response((ROOT/'backend'/'smartcar_sim'/'vision.py').read_text(encoding='utf-8'),media_type='text/plain; charset=utf-8')

@app.get('/api/scoring-rules')
async def scoring_rules(): return RULES

@app.get('/api/pipeline')
async def pipeline_status(): return latest_pipeline or {}

@app.get('/learn')
async def learn(): return FileResponse(ROOT/'docs'/'控制与传感器实验.html',media_type='text/html; charset=utf-8')

@app.get('/api/frame/{name}')
async def latest_frame(name:str):
    for h,bgr,_ in reversed(list(frames.values())):
        if h['camera']==name:
            ok,png=cv2.imencode('.png',bgr)
            if ok: return Response(png.tobytes(),media_type='image/png',headers={'X-Frame-ID':str(h['frame_id'])})
    raise HTTPException(404,detail='该摄像头尚未采集图像')

@app.get('/api/guide')
async def guide():
    return FileResponse(ROOT/'docs'/'使用指南.html',media_type='text/html; charset=utf-8')

@app.get('/api/bootstrap')
async def bootstrap():
    saved=DATA/f'{sim.experiment}.py'
    return {'state':snapshot(),'code':saved.read_text(encoding='utf-8') if saved.exists() else (ROOT/'examples'/'camera_intro.py').read_text(encoding='utf-8'),'logs':list(logs)}

@app.get('/api/examples/{name}')
async def example(name:str):
    if name not in ('camera_intro','lane_template','lane_reference','parking_template','parking_reference','ultrasonic_intro','drive_basics','ultrasonic_stop'): raise HTTPException(404)
    return {'code':(ROOT/'examples'/f'{name}.py').read_text(encoding='utf-8')}

@app.post('/api/load-example')
async def load_example(request:Request):
    body=await request.json(); name=body.get('name')
    allowed=('camera_intro','lane_template','lane_reference','parking_template','parking_reference','ultrasonic_intro','drive_basics','ultrasonic_stop')
    if name not in allowed: raise HTTPException(400,detail='未知示例')
    old=DATA/f'{sim.experiment}.py'
    if old.exists():
        folder=DATA/'history'; folder.mkdir(exist_ok=True)
        (folder/f'{sim.experiment}-{time.time_ns()}.py').write_text(old.read_text(encoding='utf-8'),encoding='utf-8')
    experiment='parking' if name.startswith('parking') or name=='ultrasonic_stop' else 'lane'
    await reset(experiment,variant=2 if name=='ultrasonic_stop' else 0,restore_devices=True)
    code=(ROOT/'examples'/f'{name}.py').read_text(encoding='utf-8-sig')
    (DATA/f'{experiment}.py').write_text(code,encoding='utf-8')
    return {'code':code,'state':snapshot()}

@app.post('/api/action')
async def action(request:Request):
    body=await request.json(); kind=body.get('type')
    try:
        if kind=='run':
            if not ui: raise ValueError('请先连接仿真窗口')
            await run_code(str(body['code']),request.url.port or 8765)
        elif kind=='stop':
            await stop_program('已停止程序并关闭设备。')
            if sim.result not in ('success','collision'): sim.result='stopped'
        elif kind=='reset': await reset(variant=int(body.get('variant',0)),restore_devices=True)
        elif kind=='experiment':
            if body.get('experiment') not in ('lane','parking'): raise ValueError('未知实验')
            await reset(body['experiment'],variant=0,restore_devices=True)
        elif kind=='device': return set_device(body['camera'],body['enabled'])
        elif kind=='ultrasonic':
            if body.get('sensor') not in sonar_enabled or not isinstance(body.get('enabled'),bool): raise ValueError('超声波参数无效')
            sonar_enabled[body['sensor']]=body['enabled']; return {'sensor':body['sensor'],'enabled':body['enabled']}
        elif kind=='configure': return configure_device(body['camera'],body['settings'])
        elif kind=='drive':
            if process: raise ValueError('请先停止 Python 程序再手动驾驶')
            sim.running=True; sim.result='manual'; sim.drive(float(body['speed']),float(body['steering']),source='manual')
        elif kind=='save':
            code=str(body['code'])
            if len(code)>200000: raise ValueError('代码过长')
            if body.get('backup'):
                folder=DATA/'history'; folder.mkdir(exist_ok=True)
                (folder/f'{sim.experiment}-{time.time_ns()}.py').write_text(code,encoding='utf-8')
            (DATA/f'{sim.experiment}.py').write_text(code,encoding='utf-8')
        else: raise ValueError('未知操作')
        return {'ok':True,'state':snapshot()}
    except (ValueError,KeyError,TypeError,SyntaxError) as exc:
        raise HTTPException(400,detail=str(exc))

@app.websocket('/ws/ui')
async def ui_socket(ws:WebSocket):
    global ui,last_ui_ping,frame_counter
    origin=ws.headers.get('origin','')
    if origin and urlparse(origin).netloc!=ws.headers.get('host'): await ws.close(code=1008); return
    if ui:
        await ws.accept(); await ws.send_json({'type':'error','message':'已有仿真窗口连接，请关闭旧窗口后刷新本页。'}); await ws.close(code=1008); return
    await ws.accept(); ui=ws; last_ui_ping=time.monotonic()
    await send(ws,{'type':'state','state':snapshot()})
    try:
        while True:
            message=await ws.receive()
            if message['type']=='websocket.disconnect': break
            if message.get('text'):
                command=json.loads(message['text'])
                if command.get('type')=='ping': last_ui_ping=time.monotonic()
                elif command.get('type')=='hidden': await stop_program('页面进入后台，已停止实验，回到页面后可重新运行。')
            elif message.get('bytes'):
                h,raw=unpack(message['bytes']); name=h.get('camera')
                if name not in devices or h.get('epoch')!=epoch or not devices[name]['enabled']: continue
                d=devices[name]
                if (h.get('width'),h.get('height'))!=(d['width'],d['height']): continue
                config=h.get('config',{})
                if config and any(config.get(k)!=d[k] for k in ('fov','pitch','height_m')): continue
                expected=d['width']*d['height']*3
                if len(raw)!=expected: continue
                frame_counter+=1
                rgb=np.frombuffer(raw,np.uint8).reshape(d['height'],d['width'],3)
                bgr=np.ascontiguousarray(rgb[:,:,::-1])
                h.update(kind='frame',frame_id=frame_counter,time=float(h['time']),config={k:d[k] for k in ('fov','pitch','height_m','width','height','fps')})
                frames[frame_counter]=(h,bgr,time.monotonic())
                while len(frames)>30: frames.popitem(last=False)
                d.update(status='running',frames=d['frames']+1,last_frame_at=time.monotonic())
                await send(worker,pack(h,bgr.tobytes()))
                await send(ws,{'type':'frame_ack','camera':name,'frame_id':frame_counter,'time':h['time']})
    except Exception as exc:
        await log('仿真连接结束：'+str(exc))
    finally:
        if ui is ws:
            ui=None; await stop_program('仿真窗口已断开，车辆已停车。'); sim.result='disconnected'

@app.websocket('/ws/worker')
async def worker_socket(ws:WebSocket):
    global worker,pending_latency_start,latest_pipeline,last_processed_frame,last_pipeline_drop_log,last_limit_notice,last_limit_notice_time
    if not run_token or not secrets.compare_digest(ws.query_params.get('token',''),run_token): await ws.close(code=1008); return
    await ws.accept(); worker=ws
    try:
        while True:
            packet=await ws.receive()
            if packet['type']=='websocket.disconnect': break
            if packet.get('bytes'):
                h,raw=unpack(packet['bytes'])
                if h.get('kind') in ('debug','pipeline') and len(raw)<4*1024*1024:
                    h['epoch']=epoch
                    frame=frames.get(h.get('frame_id'))
                    if h['kind']=='pipeline':
                        name=h.get('camera')
                        if frame is None or name!=frame[0]['camera'] or name not in devices or not devices[name]['enabled']:
                            if time.monotonic()-last_pipeline_drop_log>2:
                                last_pipeline_drop_log=time.monotonic(); await log('已丢弃过期、设备关闭或相机不匹配的处理流程。','warning')
                            continue
                        stages=h.get('stages',[])
                        if not 1<=len(stages)<=8 or sum(x.get('length',0) for x in stages)!=len(raw) or any(x.get('length',0)<=0 for x in stages): continue
                        latest_pipeline={'frame_id':h.get('frame_id'),'camera':h.get('camera'),'stages':[x['name'] for x in stages],'metrics':h.get('metrics',{}),'time':sim.time}
                    if frame:
                        ok,source=cv2.imencode('.png',frame[1])
                        if ok: await send(ui,pack({**h,'kind':'debug_source'},source.tobytes()))
                    await send(ui,pack(h,raw))
                continue
            msg=json.loads(packet.get('text','{}')); kind=msg.get('type')
            try:
                result=None
                if kind=='device': result=set_device(msg['camera'],msg['enabled'])
                elif kind=='ultrasonic':
                    if msg.get('sensor') not in sonar_enabled or not isinstance(msg.get('enabled'),bool): raise ValueError('超声波参数无效')
                    sonar_enabled[msg['sensor']]=msg['enabled']; result={'sensor':msg['sensor'],'enabled':msg['enabled']}
                elif kind=='configure': result=configure_device(msg['camera'],msg['settings'])
                elif kind=='publish':
                    if msg['topic']!='/vehicle/drive': raise ValueError('当前可发布控制话题为 /vehicle/drive')
                    command=msg['message']; sim.drive(float(command['speed_mps']),float(command['steering_rad']),source='python:'+str(msg.get('node_name','student'))[:40],frame_id=msg.get('source_frame_id'))
                    reasons=tuple(sim.limit_reasons)
                    if reasons and (reasons!=last_limit_notice or time.monotonic()-last_limit_notice_time>5):
                        last_limit_notice=reasons; last_limit_notice_time=time.monotonic()
                        await log('车辆限幅：'+'；'.join(reasons),'warning')
                    elif not reasons: last_limit_notice=()
                    source=frames.get(msg.get('source_frame_id'))
                    if source:
                        pending_latency_start=history.get(source[0].get('tick'),source[2])
                else: raise ValueError('未知节点操作')
                if msg.get('id'): await send(ws,{'type':'rpc','id':msg['id'],'result':result})
            except (ValueError,KeyError,TypeError) as exc:
                if msg.get('id'): await send(ws,{'type':'rpc','id':msg['id'],'error':str(exc)})
                else: await log('指令被拒绝：'+str(exc),'error')
    finally:
        if worker is ws: worker=None; sim.command=(0.,0.); sim.car.speed_mps=0.

DIST=ROOT/'frontend'/'dist'
if DIST.exists():
    app.mount('/',StaticFiles(directory=DIST,html=True),name='frontend')
