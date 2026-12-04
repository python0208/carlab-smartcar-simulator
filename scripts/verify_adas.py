"""Controller fixtures and deterministic gray-box QA for CARLAB ADAS."""
from pathlib import Path
import argparse
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))

# Run exactly the controllers available on the workbench.
CONTROLLERS={
    experiment:(ROOT/'examples'/f'{experiment}_reference.py').read_text(encoding='utf-8')
    for experiment in ('acc_follow','aeb','lane_avoid')
}


def graybox(experiment, variant=0, profile='basic'):
    from dataclasses import asdict
    from smartcar_sim.model import Simulation
    class Harness:
        def __init__(self):
            self.callbacks={}
            self.sim=Simulation()
            self.sim.reset(experiment,variant,profile)
            self.sim.adas.enable_radar(True)
        def create_publisher(self):
            return self
        def create_subscription(self,topic,callback):
            self.callbacks[topic]=callback
        def radar(self,name='front'):
            return self
        def camera(self,name='front'):
            return self
        def open(self):
            pass
        def spin(self):
            pass
        def log(self,message):
            pass
        def publish(self,command):
            self.sim.drive(command.speed_mps,command.steering_rad,source='python:graybox')
    ctx=Harness()
    code=CONTROLLERS[experiment].replace('from smartcar_sim import Node, DriveCommand','from smartcar_sim import DriveCommand')
    exec(code,{'Node':lambda name:ctx})
    ctx.sim.running=True
    ctx.sim.result='running'
    while ctx.sim.running:
        ctx.sim.step()
        if ctx.sim.tick%2==0 and '/vehicle/state' in ctx.callbacks:
            ctx.callbacks['/vehicle/state'](asdict(ctx.sim.car))
        if ctx.sim.adas.radar_sample and '/radar/front/detections' in ctx.callbacks:
            ctx.callbacks['/radar/front/detections'](ctx.sim.adas.radar_sample)
    return {'experiment':experiment,'variant':variant,'profile':profile,'result':ctx.sim.result,
            'time_s':round(ctx.sim.time,2),'reason':ctx.sim.adas.reason,'state':asdict(ctx.sim.car),
            **ctx.sim.adas.metrics}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--controller',choices=CONTROLLERS)
    args=parser.parse_args()
    if args.controller:
        print(CONTROLLERS[args.controller])
    else:
        outcomes=[graybox(kind,variant,profile)
                  for kind,variant in [('acc_follow',0),('aeb',0),('aeb',1),('aeb',2),('lane_avoid',0)]
                  for profile in ('basic','challenge')]
        for outcome in outcomes:
            print(json.dumps(outcome,ensure_ascii=False))
        if any(o['result']!='success' for o in outcomes):
            raise SystemExit(1)
