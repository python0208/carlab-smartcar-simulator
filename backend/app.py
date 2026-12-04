"""Local-only CARLAB runtime. One controller, one student process, one authoritative world."""
import asyncio
from collections import deque, OrderedDict
from contextlib import asynccontextmanager, suppress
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
from smartcar_sim.track import metadata as track_metadata
from smartcar_sim.scenario_data import EXPERIMENTS, ADAS_IDS, WORK_ZONES, layout_metadata
from smartcar_sim.radar import PROFILES

ROOT=Path(__file__).resolve().parent.parent
DATA=ROOT/'.smartcar-data'
DATA.mkdir(exist_ok=True)
VERSION = '1.5.0'
LEGACY_EXAMPLES = ('camera_intro','lane_template','lane_reference','parking_template','parking_reference',
                   'ultrasonic_intro','drive_basics','ultrasonic_stop')
ADAS_REFERENCES = {f'{key}_reference':key for key in ADAS_IDS}
EXAMPLES = LEGACY_EXAMPLES + tuple(EXPERIMENTS[key].example for key in ADAS_IDS) + tuple(ADAS_REFERENCES)
EXAMPLE_EXPERIMENT = {entry.example:key for key,entry in EXPERIMENTS.items()} | {
    'lane_reference':'lane','parking_reference':'parking','ultrasonic_stop':'parking', **ADAS_REFERENCES}
PUBLIC_EXPERIMENTS = [entry.public() for entry in EXPERIMENTS.values()]
ADAS_MESSAGES = {
    'adas_collision':'发生目标碰撞。','adas_road_exit':'车身驶出道路。',
    'adas_lane_departure':'在当前区域偏离指定车道。','acc_gap_quality':'未达到跟车车距要求。',
    'aeb_approach_speed':'通过预备线时车速不在规定范围内。','aeb_false_brake':'邻道车辆引起误制动。',
    'aeb_watchdog_stop':'车辆停稳，但未持续收到 Python 制动指令。',
    'aeb_stop_margin':'停稳后的车距余量不足。','adas_timeout':'在规定时间内未完成任务。',
    'avoid_wrong_route':'检查点顺序或行驶方向有误。','avoid_return_lane':'绕行区结束前未返回原车道。',
}
TRACK_IDENTITY = track_metadata()
CAPTURE_TIMEOUT = 3.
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
ui_visible=True
active_trial=None
latest_report=None
pause_reason=None
resume_until=0.
drive_generation=0
capture_generation=0
minimum_frame_id=0
resuming_worker=False
actions=asyncio.Lock()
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
    s=sim.state()
    s['ranges']=sonar_readings(s['ranges'])
    if s['adas']:
        s['adas']['reason_label']=ADAS_MESSAGES.get(s['adas']['reason'])
        s['adas']['chart_point']=sim.adas.trace[-1] if sim.adas.trace else None
    s['ultrasonic_devices']={n:{'enabled':v} for n,v in sonar_enabled.items()}
    s['code_sha256']=code_hash
    s['epoch']=epoch
    s['capture_generation']=capture_generation
    s['devices']=devices
    s['program_running']=process is not None and process.returncode is None
    s['trial_active']=active_trial is not None
    s['pause_reason']=pause_reason
    s['report_available']=latest_report is not None
    s['course_events']=(list(active_trial['events'])[-8:] if active_trial else
                        latest_report['course_events'][-8:] if latest_report and latest_report['result']==sim.result
                        and latest_report['experiment']==sim.experiment else [])
    s['latency_p95_ms']=round(float(np.percentile(latencies,95)),1) if latencies else None
    return s

def sonar_readings(ranges=None):
    return [{**r,'enabled':sonar_enabled[r['sensor']],'valid':r['valid'] and sonar_enabled[r['sensor']], 'distance_m':r['distance_m'] if sonar_enabled[r['sensor']] else None} for r in (sim.ranges() if ranges is None else ranges)]

async def log(message,level='info'):
    item={'type':'log','message':str(message)[:4000],'level':level,'time':round(sim.time,2)}
    logs.append(item); await send(ui,item)

async def stop_program(reason=None):
    global process,worker,run_token
    p=process; process=None; run_token=''
    sim.stop()
    if sim.adas: sim.adas.enable_radar(False)
    for device in devices.values(): device.update(enabled=False,status='off')
    socket=worker; worker=None
    if socket:
        try: await socket.close()
        except RuntimeError: pass
    if p and p.returncode is None:
        try:
            parent=psutil.Process(p.pid)
            for child in parent.children(recursive=True):
                try: child.kill()
                except psutil.NoSuchProcess: pass
            p.kill(); await asyncio.wait_for(p.wait(),3)
        except (ProcessLookupError,psutil.NoSuchProcess,asyncio.TimeoutError): pass
    if reason: await log(reason)

async def reset(experiment=None,variant=None,restore_devices=False,radar_profile=None,radar_seed=None):
    global epoch,frame_counter,latest_pipeline,last_processed_frame,pending_latency_start
    global code_hash, capture_generation, minimum_frame_id, pause_reason
    if active_trial:
        await finish_trial('stopped','已重置或切换实验。')
    else:
        await stop_program()
    code_hash=''
    capture_generation=0
    minimum_frame_id=0
    pause_reason=None
    sim.reset(experiment or sim.experiment,sim.start_variant if variant is None else variant,
              radar_profile or sim.radar_profile,sim.radar_seed if radar_seed is None else radar_seed)
    epoch=secrets.token_hex(8); frame_counter=0; frames.clear(); history.clear(); latencies.clear(); latest_pipeline=None; last_processed_frame=None; pending_latency_start=None
    sonar_enabled.update({n:True for n in sonar_enabled})
    for d in devices.values():
        d.update(frames=0,last_frame_at=0.)
        if restore_devices: d.update(width=320,height=240,fps=15,fov=70.,pitch=18.,height_m=.18,noise=0.)
    await log('实验已重置，设备关闭，等待运行代码。')
    await send(ui,{'type':'state','state':snapshot()})

def set_radar(sensor, enabled):
    if sim.adas is None:
        raise ValueError('当前实验没有前向雷达')
    if sensor!='front' or not isinstance(enabled,bool):
        raise ValueError('前向雷达参数无效')
    return sim.adas.enable_radar(enabled)


def select_experiment(body):
    key=body.get('experiment')
    if key not in EXPERIMENTS:
        raise ValueError('未知实验')
    variant=body.get('variant',0)
    profile=body.get('radar_profile','basic')
    seed=body.get('seed',7)
    if type(variant) is not int or not 0<=variant<len(EXPERIMENTS[key].variants):
        raise ValueError('未知测试工况')
    if profile not in PROFILES or type(seed) is not int or not 0<=seed<=2**32-1:
        raise ValueError('雷达模式或随机种子无效')
    return key,variant,profile,seed


def report_map():
    key=EXPERIMENTS[sim.experiment].map_id
    if key=='track':
        identity={'id':TRACK_IDENTITY['id'],'geometry_sha256':TRACK_IDENTITY['geometry_sha256']}
        if sim.adas:
            identity['work_zone_sha256']=hashlib.sha256(json.dumps(WORK_ZONES).encode()).hexdigest()
        return identity
    if key=='parking':
        return {'id':'vertical-parking'}
    return layout_metadata(key)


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

def begin_trial(mode):
    global active_trial, drive_generation
    drive_generation += 1
    active_trial = {
        'trial_id': secrets.token_hex(12),
        'mode': mode,
        'started_unix_s': time.time(),
        'events': deque(maxlen=250),
    }
    sim.running=True
    sim.result='running' if mode == 'python' else 'manual'


def trial_event(kind, detail=None):
    if active_trial:
        active_trial['events'].append({'type':kind,'time_s':round(sim.time,2),'detail':detail})


async def finish_trial(result, reason):
    global active_trial, latest_report, pause_reason
    trial=active_trial
    if not trial:
        return
    trial_event(result, reason)
    active_trial=None
    pause_reason=None
    sim.result=result
    report=snapshot()
    report.update(
        schema_version=1, application_version=VERSION, stage='practice',
        trial_id=trial['trial_id'], mode=trial['mode'], started_unix_s=trial['started_unix_s'],
        ended_unix_s=time.time(), elapsed_sim_s=round(sim.time, 2), running=False,
        program_running=False, reason=reason, start_variant=sim.start_variant,
        course_events=list(trial['events']),
        map=report_map(),
        devices={name:{key: d[key] for key in ('enabled','width','height','fps','fov','pitch','height_m','noise')}
                 for name,d in devices.items()},
    )
    if sim.adas:
        report['adas'].update(trace=list(sim.adas.trace),events=sim.adas.events)
    save_error=None
    path=DATA/'last-result.json'
    temporary=path.with_suffix('.tmp')
    try:
        temporary.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
        temporary.replace(path)
        latest_report=report
    except OSError as exc:
        save_error=exc
    await stop_program(reason)
    if save_error:
        await log(f'保存实验报告失败：{save_error}','error')
    await send(ui,{'type':'state','state':snapshot()})


async def pause_trial(reason):
    global pause_reason, pending_latency_start
    if not active_trial or sim.result == 'paused':
        return
    sim.running=False
    sim.result='paused'
    pending_latency_start=None
    pause_reason=reason
    trial_event('paused', reason)
    await send(ui, {'type':'state','state':snapshot()})


async def complete_resume():
    global pause_reason, drive_generation, resuming_worker
    if sim.result != 'resuming' or not ui_visible or resuming_worker:
        return
    if any(d['enabled'] and d['status']!='running' for d in devices.values()):
        return
    # Work that started before the pause retains its old generation.
    resuming_worker=True
    try:
        drive_generation+=1
        generation=capture_generation
        await send(worker,{'type':'timeline','generation':drive_generation})
        if sim.result != 'resuming' or generation != capture_generation or not ui_visible or not active_trial:
            return
        fresh={}
        for header, pixels, _ in reversed(frames.values()):
            if header['frame_id'] < minimum_frame_id:
                break
            fresh.setdefault(header['camera'], (header,pixels))
        sim.clear_pending_drive()
        if sim.adas: sim.adas.reset_buffers()
        sim.running=True
        sim.result='running' if active_trial['mode']=='python' else 'manual'
        pause_reason=None
        trial_event('resumed')
        await send(ui,{'type':'state','state':snapshot()})
        for header,pixels in fresh.values():
            if sim.running and generation == capture_generation:
                await send(worker,pack(header,pixels.tobytes()))
    finally:
        resuming_worker=False


async def resume_trial():
    global resume_until, capture_generation, minimum_frame_id, last_ui_ping
    if sim.result != 'paused' or not active_trial or not ui or not ui_visible:
        raise ValueError('请在实验窗口前台继续已暂停的实验。')
    if active_trial['mode']=='python' and (process is None or process.returncode is not None):
        raise ValueError('Python 程序已结束，请重新运行。')
    capture_generation+=1
    minimum_frame_id=frame_counter+1
    sim.result='resuming'
    last_ui_ping=time.monotonic()
    resume_until=last_ui_ping+CAPTURE_TIMEOUT
    for d in devices.values():
        if d['enabled']:
            d['status']='starting'
    await send(ui,{'type':'state','state':snapshot()})
    await complete_resume()


async def read_output(p):
    global process
    try:
        while True:
            line=await p.stdout.readline()
            if not line: break
            if process is p:
                await log(line.decode('utf-8',errors='replace').rstrip())
        code=await p.wait()
        if process is p:
            await finish_trial('error' if code else 'stopped', f'Python 程序已退出（退出码 {code}）。')
    except (OSError, ValueError) as exc:
        if process is p:
            await finish_trial('error', f'读取 Python 输出失败：{exc}')

async def run_code(code,port):
    global process,run_token,code_hash
    if len(code)>200000: raise ValueError('代码过长')
    compile(code,'student.py','exec')
    await reset()
    code_hash=hashlib.sha256(code.encode('utf-8')).hexdigest()
    (DATA/f'{sim.experiment}.py').write_text(code,encoding='utf-8')
    code_path=DATA/'student.py'; code_path.write_text(code,encoding='utf-8')
    run_token=secrets.token_urlsafe(32)
    env=os.environ.copy(); env.update(PYTHONPATH=str(ROOT/'backend'),PYTHONUTF8='1',PYTHONUNBUFFERED='1',SMARTCAR_URL=f'ws://127.0.0.1:{port}/ws/worker?token={run_token}')
    process=await asyncio.create_subprocess_exec(sys.executable,'-u',str(code_path),cwd=DATA,env=env,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT,limit=262144)
    begin_trial('python')
    asyncio.create_task(read_output(process))
    if not ui:
        await finish_trial('disconnected','仿真窗口已断开，实验已结束。')
        return
    if not ui_visible:
        await pause_trial('页面切到了后台。回到页面后点击继续。')
    await log('Python 程序已启动。控制指令单位：米/秒、弧度。')

async def loop():
    global pending_latency_start
    next_step=time.monotonic()
    last_state=0.
    while True:
        next_step+=.02
        await asyncio.sleep(max(0,next_step-time.monotonic()))
        now=time.monotonic()
        if now-next_step>.2: next_step=now
        if sim.running and ui and now-last_ui_ping>CAPTURE_TIMEOUT:
            await finish_trial('disconnected','仿真窗口未响应，实验已结束。')
        if sim.result=='resuming':
            if now>resume_until:
                await pause_trial('相机未收到新画面。检查设备和场景后再点击继续。')
            else:
                await complete_resume()
        if sim.running:
            course=sim.course
            previous_exits, previous_laps, previous_reason=course.road_exits, course.total, course.reason
            sim.step()
            if sim.experiment=='lane':
                if course.road_exits != previous_exits:
                    trial_event('road_exit')
                elif course.reason and course.reason != previous_reason:
                    trial_event(course.reason)
                if course.total != previous_laps:
                    trial_event('valid_lap', course.consecutive)
                if sim.running:
                    sim.score.episode('camera_off',not devices['front']['enabled'] and abs(sim.car.speed_mps)>.05,sim.time)
            if not sim.running and sim.result in ('success','collision','failed'):
                reason=ADAS_MESSAGES.get(sim.adas.reason) if sim.adas else None
                await finish_trial(sim.result,reason or ('实验完成。' if sim.result=='success' else '检测到碰撞，实验已结束。'))
            elif worker and sim.adas and sim.adas.radar_sample:
                await send(worker,{'type':'clock','time':sim.time})
                if sim.running and sim.adas.radar_sample:
                    await send(worker,{'type':'topic','topic':'/radar/front/detections',
                                       'message':sim.adas.radar_sample})
            if pending_latency_start is not None:
                latencies.append((now-pending_latency_start)*1000)
                pending_latency_start=None
            history[sim.tick]=now
            while len(history)>200: history.popitem(last=False)
        if sim.result not in ('paused','resuming'):
            for d in devices.values():
                if d['enabled'] and now-d['last_frame_at']>CAPTURE_TIMEOUT:
                    d['status']='waiting'
        if (sim.running and sim.tick%2==0) or (not sim.running and now-last_state>=.25):
            last_state=now
            state=snapshot()
            await send(ui,{'type':'state','state':state})
            if worker and sim.running:
                await send(worker,{'type':'clock','time':sim.time})
                await send(worker,{'type':'topic','topic':'/vehicle/dynamics','message':state['physics']['telemetry']})
                own=state['car']
                message={**own,'goal':state['goal']} if not sim.adas else own
                await send(worker,{'type':'topic','topic':'/vehicle/state','message':{**message,'time':sim.time}})
                if sim.tick%10==0:
                    await send(worker,{'type':'topic','topic':'/ultrasonic/ranges','message':[r for r in state['ranges'] if r['enabled']]})


@asynccontextmanager
async def lifespan(app):
    global latest_report
    try:
        stored=json.loads((DATA/'last-result.json').read_text(encoding='utf-8'))
        if stored.get('schema_version') == 1 and isinstance(stored.get('trial_id'), str) and isinstance(stored.get('course_events'),list):
            latest_report=stored
    except (OSError,ValueError,AttributeError):
        pass
    task=asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        if active_trial:
            await finish_trial('stopped','本机服务已关闭。')
        else:
            await stop_program()

app=FastAPI(title='CARLAB local runtime',lifespan=lifespan)

@app.middleware('http')
async def local_only(request:Request,call_next):
    host=request.headers.get('host','').split(':')[0]
    if host not in ('127.0.0.1','localhost','testserver'): return __import__('starlette.responses',fromlist=['JSONResponse']).JSONResponse({'error':'仅允许本机访问'},403)
    origin=request.headers.get('origin')
    if origin and urlparse(origin).netloc!=request.headers.get('host'): return __import__('starlette.responses',fromlist=['JSONResponse']).JSONResponse({'error':'禁止跨站请求'},403)
    return await call_next(request)

@app.get('/api/health')
async def health(): return {'application':'carlab','version':VERSION}

@app.get('/api/experiments/latest-report')
async def download_report():
    if latest_report is None:
        raise HTTPException(404,detail='尚无 v1.4 实验报告')
    return Response(json.dumps(latest_report,ensure_ascii=False,indent=2),media_type='application/json',
                    headers={'Content-Disposition':f'attachment; filename="CARLAB-{latest_report["trial_id"]}.json"'})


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
        if active_trial: raise ValueError('请先停止实验再调整车辆物理参数')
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
    has_saved_code=saved.exists()
    default_example='' if has_saved_code else 'camera_intro' if sim.experiment=='lane' else EXPERIMENTS[sim.experiment].example
    code_path=saved if has_saved_code else ROOT/'examples'/f'{default_example}.py'
    return {'state':snapshot(),'code':code_path.read_text(encoding='utf-8-sig'),'logs':list(logs),
            'has_saved_code':has_saved_code,'default_example':default_example,'experiments':PUBLIC_EXPERIMENTS}

@app.get('/api/examples/{name}')
async def example(name:str):
    if name not in EXAMPLES: raise HTTPException(404)
    return {'code':(ROOT/'examples'/f'{name}.py').read_text(encoding='utf-8')}

@app.post('/api/load-example')
async def load_example(request:Request):
    body=await request.json()
    async with actions:
        return await install_example(body.get('name'))


async def install_example(name):
    if name not in EXAMPLES: raise HTTPException(400,detail='未知示例')
    experiment=EXAMPLE_EXPERIMENT.get(name,sim.experiment)
    for key in dict.fromkeys((sim.experiment,experiment)):
        original=DATA/f'{key}.py'
        if original.exists():
            folder=DATA/'history'
            folder.mkdir(exist_ok=True)
            (folder/f'{key}-{time.time_ns()}.py').write_text(original.read_text(encoding='utf-8'),encoding='utf-8')
    variant=2 if name=='ultrasonic_stop' else sim.start_variant if experiment==sim.experiment else 0
    await reset(experiment,variant=variant,restore_devices=True)
    code=(ROOT/'examples'/f'{name}.py').read_text(encoding='utf-8-sig')
    (DATA/f'{experiment}.py').write_text(code,encoding='utf-8')
    return {'code':code,'state':snapshot()}

@app.post('/api/action')
async def action(request:Request):
    body=await request.json()
    async with actions:
        return await apply_action(body, request.url.port or 8765)


async def apply_action(body, port):
    kind=body.get('type')
    try:
        if kind=='run':
            if not ui or not ui_visible: raise ValueError('请先在前台连接仿真窗口')
            await run_code(str(body['code']),port)
        elif kind=='pause':
            await pause_trial('已手动暂停。')
        elif kind=='resume':
            await resume_trial()
        elif kind=='stop':
            if active_trial:
                await finish_trial('stopped','已手动停止程序并关闭设备。')
            else:
                await stop_program()
        elif kind=='reset':
            variant=body.get('variant',sim.start_variant)
            if sim.adas:
                select_experiment({'experiment':sim.experiment,'variant':variant})
            await reset(variant=int(variant),restore_devices=True)
        elif kind=='experiment':
            key,variant,profile,seed=select_experiment(body)
            await reset(key,variant=variant,restore_devices=True,radar_profile=profile,radar_seed=seed)
        elif kind=='radar': return set_radar(body['sensor'],body['enabled'])
        elif kind=='device': return set_device(body['camera'],body['enabled'])
        elif kind=='ultrasonic':
            if body.get('sensor') not in sonar_enabled or not isinstance(body.get('enabled'),bool): raise ValueError('超声波参数无效')
            sonar_enabled[body['sensor']]=body['enabled']; return {'sensor':body['sensor'],'enabled':body['enabled']}
        elif kind=='configure': return configure_device(body['camera'],body['settings'])
        elif kind=='drive':
            if process: raise ValueError('请先停止 Python 程序再手动驾驶')
            if sim.result in ('paused','resuming'): raise ValueError('请先继续仿真实验')
            speed,steering=float(body['speed']),float(body['steering'])
            if not math.isfinite(speed) or not math.isfinite(steering): raise ValueError('速度与转角必须是有限数值')
            if not active_trial:
                await reset()
                begin_trial('manual')
            sim.drive(speed,steering,source='manual')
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
    global ui,last_ui_ping,frame_counter,ui_visible
    origin=ws.headers.get('origin','')
    if origin and urlparse(origin).netloc!=ws.headers.get('host'): await ws.close(code=1008); return
    if ui:
        await ws.accept(); await ws.send_json({'type':'error','message':'已有仿真窗口连接，请关闭旧窗口后刷新本页。'}); await ws.close(code=1008); return
    await ws.accept(); ui=ws; ui_visible=True; last_ui_ping=time.monotonic()
    await send(ws,{'type':'state','state':snapshot()})
    try:
        while True:
            message=await ws.receive()
            if message['type']=='websocket.disconnect': break
            if message.get('text'):
                command=json.loads(message['text'])
                if command.get('type')=='ping': last_ui_ping=time.monotonic()
                elif command.get('type') in ('hidden','visibility'):
                    ui_visible=command.get('visible',False) is True
                    if not ui_visible:
                        await pause_trial('页面切到了后台。回到页面后点击继续。')
                    else:
                        last_ui_ping=time.monotonic()
            elif message.get('bytes'):
                h,raw=unpack(message['bytes']); name=h.get('camera')
                if not ui_visible or sim.result=='paused': continue
                if h.get('capture_generation',0)!=capture_generation: continue
                if sim.result=='resuming' and h.get('tick')!=sim.tick: continue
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
                if sim.result=='resuming':
                    await complete_resume()
                elif sim.running:
                    await send(worker,pack(h,bgr.tobytes()))
                await send(ws,{'type':'frame_ack','camera':name,'frame_id':frame_counter,'time':h['time']})
    except Exception as exc:
        await log('仿真连接结束：'+str(exc))
    finally:
        if ui is ws:
            ui=None
            await finish_trial('disconnected','仿真窗口已断开，实验已结束。')

@app.websocket('/ws/worker')
async def worker_socket(ws:WebSocket):
    global worker,pending_latency_start,latest_pipeline,last_processed_frame,last_pipeline_drop_log,last_limit_notice,last_limit_notice_time
    if not run_token or not secrets.compare_digest(ws.query_params.get('token',''),run_token): await ws.close(code=1008); return
    await ws.accept(); worker=ws
    await send(ws,{'type':'timeline','generation':drive_generation})
    try:
        while True:
            packet=await ws.receive()
            if packet['type']=='websocket.disconnect': break
            if packet.get('bytes'):
                if not sim.running: continue
                h,raw=unpack(packet['bytes'])
                if h.get('frame_id',0) and h['frame_id']<minimum_frame_id: continue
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
                        h['capture_time']=frame[0]['time']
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
                elif kind=='radar': result=set_radar(msg['sensor'],msg['enabled'])
                elif kind=='publish':
                    if msg['topic']!='/vehicle/drive': raise ValueError('当前可发布控制话题为 /vehicle/drive')
                    source_frame_id=msg.get('source_frame_id')
                    if not sim.running or msg.get('generation')!=drive_generation:
                        continue
                    if source_frame_id and source_frame_id<minimum_frame_id: continue
                    radar_id=msg.get('radar_frame_id')
                    if radar_id is not None and (not sim.adas or not any(
                        f['frame_id']==radar_id and sim.time-f['time']<=.35 for f in sim.adas.recent_frames)):
                        continue
                    command=msg['message']
                    source_name='system:worker_close' if msg.get('closing') else 'python:'+str(msg.get('node_name','student'))[:40]
                    sim.drive(float(command['speed_mps']),float(command['steering_rad']),source=source_name,
                              frame_id=source_frame_id,radar_frame=radar_id)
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
        if worker is ws:
            worker=None
            if sim.running: sim.clear_pending_drive()

DIST=ROOT/'frontend'/'dist'
if DIST.exists():
    app.mount('/',StaticFiles(directory=DIST,html=True),name='frontend')
