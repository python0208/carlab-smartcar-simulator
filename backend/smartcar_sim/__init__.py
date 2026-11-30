"""CARLAB teaching API. ROS-style concepts; not an rclpy replacement."""
from dataclasses import dataclass
import json, math, os, queue, threading, time, uuid
import numpy as np
from websockets.sync.client import connect
from .protocol import pack, unpack

@dataclass
class DriveCommand:
    speed_mps: float = 0.
    steering_rad: float = 0.

@dataclass
class CameraFrame:
    image: np.ndarray
    frame_id: int
    time: float
    camera: str
    config: dict | None = None

class Camera:
    def __init__(self,node,name): self.node,self.name=node,name
    def open(self): return self.node._rpc('device',camera=self.name,enabled=True)
    def close(self): return self.node._rpc('device',camera=self.name,enabled=False)
    def configure(self,**settings): return self.node._rpc('configure',camera=self.name,settings=settings)

class Ultrasonic:
    def __init__(self,node,name): self.node,self.name=node,name
    def open(self): return self.node._rpc('ultrasonic',sensor=self.name,enabled=True)
    def close(self): return self.node._rpc('ultrasonic',sensor=self.name,enabled=False)

class Publisher:
    def __init__(self,node,topic): self.node,self.topic=node,topic
    def publish(self,message,source_frame_id=None):
        if isinstance(message,DriveCommand): message=vars(message)
        self.node._send({'type':'publish','topic':self.topic,'message':message,'source_frame_id':source_frame_id if source_frame_id is not None else getattr(self.node,'_source_frame_id',None),'node_name':self.node.name})

class Node:
    def __init__(self,name='student'):
        self.name=name; self._callbacks={}; self._timers=[]; self._events=queue.Queue(maxsize=16)
        self._pending={}; self._closed=False; self.time=0.; self._lock=threading.Lock()
        url=os.environ.get('SMARTCAR_URL')
        if not url: raise RuntimeError('请在 CARLAB 网页编辑器中运行此程序。')
        self._ws=connect(url,max_size=8*1024*1024,open_timeout=5)
        self._thread=threading.Thread(target=self._reader,daemon=True); self._thread.start()

    def _send(self,payload):
        with self._lock: self._ws.send(json.dumps(payload,ensure_ascii=False))

    def _rpc(self,kind,**kwargs):
        key=uuid.uuid4().hex; event=threading.Event(); slot=[event,None]; self._pending[key]=slot
        self._send({'type':kind,'id':key,**kwargs})
        if not event.wait(8): self._pending.pop(key,None); raise TimeoutError('设备请求超时，请检查仿真窗口是否连接。')
        self._pending.pop(key,None)
        if slot[1].get('error'): raise RuntimeError(slot[1]['error'])
        return slot[1].get('result')

    def _reader(self):
        try:
            for raw in self._ws:
                if isinstance(raw,bytes):
                    h,data=unpack(raw)
                    frame=CameraFrame(np.frombuffer(data,np.uint8).reshape(h['height'],h['width'],3).copy(),h['frame_id'],h['time'],h['camera'],h.get('config'))
                    event=('/camera/'+h['camera']+'/image',frame)
                else:
                    msg=json.loads(raw)
                    if msg['type']=='rpc':
                        slot=self._pending.get(msg['id'])
                        if slot: slot[1]=msg; slot[0].set()
                        continue
                    if msg['type']=='clock': self.time=msg['time']; continue
                    if msg['type']!='topic': continue
                    event=(msg['topic'],msg['message'])
                try: self._events.put_nowait(event)
                except queue.Full:
                    try: self._events.get_nowait()
                    except queue.Empty: pass
                    try: self._events.put_nowait(event)
                    except queue.Full: pass
        except Exception:
            pass
        finally: self._closed=True

    def create_publisher(self,topic='/vehicle/drive'): return Publisher(self,topic)
    def create_subscription(self,topic,callback): self._callbacks[topic]=callback
    def create_timer(self,period_s,callback):
        if period_s<=0: raise ValueError('定时器周期必须大于零')
        self._timers.append([period_s,callback,self.time])
    def camera(self,name='front'):
        if name not in ('front','rear'): raise ValueError('摄像头名称为 front 或 rear')
        return Camera(self,name)
    def ultrasonic(self,name='front'):
        if name not in ('front','rear','left','right'): raise ValueError('超声波名称为 front/rear/left/right')
        return Ultrasonic(self,name)
    def show_pipeline(self,stages,frame_id,camera='front',metrics=None):
        import cv2
        if not isinstance(stages,dict) or not 1<=len(stages)<=8: raise ValueError('处理流程需包含 1–8 个图像阶段')
        descriptors=[]; buffers=[]
        for name,image in stages.items():
            if image.dtype!=np.uint8: image=np.clip(image,0,255).astype(np.uint8)
            if image.ndim not in (2,3) or image.shape[0]>1080 or image.shape[1]>1920: raise ValueError('处理阶段图像尺寸无效')
            ok,jpg=cv2.imencode('.jpg',image,[cv2.IMWRITE_JPEG_QUALITY,82])
            if not ok: raise ValueError('阶段图像编码失败')
            data=jpg.tobytes(); buffers.append(data); descriptors.append({'name':str(name)[:80],'length':len(data)})
        header={'kind':'pipeline','frame_id':int(frame_id),'camera':camera,'stages':descriptors,'metrics':metrics or {}}
        with self._lock: self._ws.send(pack(header,b''.join(buffers)))
    def log(self,message): print(f'[{self.time:6.2f}s] {message}',flush=True)
    def show_image(self,title,image,frame_id=0,camera='front'):
        import cv2
        if image.dtype!=np.uint8: image=np.clip(image,0,255).astype(np.uint8)
        if image.ndim not in (2,3) or image.shape[0]>1080 or image.shape[1]>1920: raise ValueError('调试图像尺寸无效')
        ok,png=cv2.imencode('.png',image)
        if ok:
            with self._lock: self._ws.send(pack({'kind':'debug','title':str(title)[:80],'frame_id':frame_id,'camera':camera},png.tobytes()))
    def spin(self):
        try:
            while not self._closed:
                try:
                    topic,msg=self._events.get(timeout=.01)
                    if topic in self._callbacks:
                        self._source_frame_id=msg.frame_id if isinstance(msg,CameraFrame) else None
                        try: self._callbacks[topic](msg)
                        finally: self._source_frame_id=None
                except queue.Empty: pass
                for timer in self._timers:
                    if self.time-timer[2]>=timer[0]-1e-8:
                        timer[2]=self.time; timer[1]()
        finally: self.close()
    def close(self):
        if not self._closed:
            try: self._send({'type':'publish','topic':'/vehicle/drive','message':{'speed_mps':0,'steering_rad':0}})
            except Exception: pass
        self._closed=True; self._ws.close()
