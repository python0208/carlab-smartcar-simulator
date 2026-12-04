"""Build the original Blender environments and matching collision geometry for CARLAB ADAS."""
from pathlib import Path
import importlib.util
import json
import math
import sys

import bpy

sys.path.insert(0,str(Path(__file__).resolve().parent))
import build_assets as b
sys.path.insert(0,str(b.ROOT/'backend'/'smartcar_sim'))
import acc_track as circuit

SPEC=importlib.util.spec_from_file_location('adas_layout',b.ROOT/'backend'/'smartcar_sim'/'scenario_data.py')
layout=importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name]=layout
SPEC.loader.exec_module(layout)


def module_palette():
    b.palette()
    for name,color in {
        'river_teal':(.05,.24,.26),'river_edge':(.19,.38,.39),'mist':(.53,.64,.61),
        'deck':(.36,.43,.44),'steel_blue':(.12,.23,.29),'river_asphalt':(.135,.17,.185),
        'warm_stone':(.47,.34,.22),'test_asphalt':(.125,.124,.116),
        'amber':(.94,.43,.045),'test_cream':(.72,.65,.49),'bay_slate':(.225,.23,.21),
        'brick':(.45,.20,.14),'equipment':(.29,.32,.28),
        'race_red':(.66,.068,.041),'race_blue':(.055,.28,.43),'runoff':(.13,.31,.34),
        'race_grass':(.20,.32,.19),'grandstand':(.30,.39,.43),'race_ink':(.065,.085,.115),
    }.items():
        b.material(name,color,.74)


def slab(name,x,y,width,depth,top,material,bevel=.0):
    return b.box(name,(x,y,top-.06),(width,depth,.12),material,bevel)


def road(map_id, paving):
    meta=layout.layout_metadata(map_id)
    length=meta['length_m']
    half=meta['half_width_m']
    x=length/2
    slab('Drivable test road',x,0.,length+1.,2*half,0.,paving)
    for side in (-1,1):
        b.paint_rect(f'Lane edge {side}',x,side*(half-.024),length+.96,.026)
    for n in range(int(length/.48)+1):
        b.paint_rect(f'Divider {n:02d}',n*.48,0,.22,.027)
    return length, half


def river():
    width=circuit.HALF_WIDTH
    slab('Riverside base',-.7,1.6,20.3,14.6,-.29,'river_teal',.10)
    slab('Circuit landscape',-.7,-.03,19.3,10.55,-.038,'race_grass',.09)
    for left,right in ((width+.24,width+.008),(-width-.008,-width-.24)):
        b.route_ribbon('Painted asphalt runoff',left,right,-.007,'runoff',geometry=circuit)
    b.route_ribbon('Racing surface',width,-width,0.,'river_asphalt',bottom=-.028,geometry=circuit)
    for offset in (-width+.025,width-.025):
        b.route_ribbon('White track edge',offset+.014,offset-.014,b.PAINT_Z,'line_white',geometry=circuit)

    def painted_strip(name,start,length,left,right,z,material):
        steps=max(3,math.ceil(length/.046))
        points=[start+length*i/steps for i in range(steps+1)]
        edges=[[(*circuit.sample_center(s,offset)[:2],z) for s in points] for offset in (left,right)]
        verts=edges[0]+edges[1]
        n=len(points)
        faces=[(i,n+i,n+i+1,i+1) for i in range(n-1)]
        b.poly_mesh(name,verts,faces,material)

    for i in range(math.floor(circuit.CENTER_LENGTH/.55)):
        painted_strip('Dashed race divider',i*.55,.25,.014,-.014,b.PAINT_Z,'line_white')
    curb_spans=((8.02,14.82),(15.25,23.9),(24.45,34.96))
    for start,end in curb_spans:
        for i in range(math.floor((end-start)/.26)):
            material='race_red' if i%2==0 else 'line_white'
            for left,right in ((width+.12,width+.002),(-width-.002,-width-.12)):
                painted_strip('Red and white kerb',start+i*.26,.26,left,right,.008,material)
    start_x,start_y,_=circuit.sample_center(0.)
    for row in range(2):
        for column in range(12):
            b.paint_rect('Timing checker',start_x+(row-.5)*.085,start_y+(column-5.5)*.115,
                         .085,.115,'line_white' if (row+column)%2==0 else 'race_ink',z=.003)

    for side in (-1,1):
        b.box('Timing gantry support',(start_x,start_y+side*.94,.44),(.105,.105,.88),'steel_blue',.015)
    b.box('Timing gantry',(start_x,start_y,.87),(.22,2.0,.16),'race_ink',.025)
    b.text('Timing gantry title','CARLAB GRAND PRIX',(start_x-.118,start_y,.873),.10,'line_white',
           rotation=(math.pi/2,0,-math.pi/2))
    for i in range(5):
        b.box('Start lamp',(start_x-.118,start_y+(i-2)*.16,.785),(.046,.064,.041),'race_red',.008)

    slab('Pit lane platform',.10,-4.63,7.2,.69,-.012,'river_asphalt',.02)
    for i in range(8):
        x=-2.7+.77*i
        b.paint_rect('Pit lane stripe',x,-4.57,.025,.44,'line_white')
        b.box('Pit garage bay',(x,-5.0,.24),(.64,.41,.48),'grandstand',.024)
        b.box('Garage visor',(x,-4.77,.39),(.64,.070,.068),'race_red',.008)
    for side in (-1,1):
        for i in range(24):
            x=-2.92+i*.30
            b.box('Pit retaining guard',(x,-3.3+side*.91,.067),(.26,.045,.17),
                  'line_white' if i%3 else 'race_blue',.008)
    slab('Grandstand esplanade',-.37,4.67,4.65,1.28,-.018,'deck',.038)
    for i in range(5):
        b.box('Grandstand terrace',(-.37,4.21+i*.18,.055+i*.075),(4.15,.24,.11+i*.15),
              'grandstand' if i%2 else 'race_blue',.017)
    for i in range(7):
        b.box('Spectator canopy pole',(-2.31+i*.647,5.09,.53),(.025,.032,.98),'race_ink',.003)
    b.box('Spectator canopy',(-.37,5.15,1.0),(4.40,.49,.072),'race_ink',.02)
    b.text('Grandstand lettering','RIVERSIDE / MOTOR CIRCUIT',(-.35,5.31,1.047),.18,'line_white')

    for i,station in enumerate((7.18,16.3,25.9)):
        x,y,yaw=circuit.sample_center(station,-1.04)
        b.sign(x,y,('HAIRPIN','S BENDS','SECTOR 3')[i],('T01','S02','S03')[i],yaw,.55)
    for i in range(17):
        x=-7.75+i*.91
        b.box('Quay edge',(x,5.13,.005),(.76,.055,.088),'deck',.012)
        if i%2==0:
            b.box('Water light stroke',(x,5.76+.61*math.sin(i),-.224),(.57,.025,.006),'river_edge',.002)
    for i,(x,y) in enumerate(((-5.6,1.36),(-6.3,.72),(-4.5,.84),(3.28,-1.34),(4.6,-1.15),
                              (3.63,-.44),(-2.,-1.6),(5.,4.58),(-6.8,4.63),(6.4,3.7))):
        b.tree(x,y,.38+.1*(i%3),101+i)
    return (10.5,-16.5,17.5),(-.63,.12,0.),37


def lab():
    length,half=road('braking_lab','test_asphalt')
    x=length/2
    slab('Testing apron',x,0.,length+3.,6.4,-.048,'bay_slate',.075)
    slab('Instrumentation apron',x,-1.45,length+1.,1.24,-.021,'test_cream',.022)
    slab('Control bay slab',10,1.99,4.5,1.34,-.012,'warm_stone',.032)
    for i in range(15):
        s=float(i)
        b.paint_rect(f'Distance index {i}',s,-.63,.019,.115,'line_white')
        if i%2==0:
            b.text(f'Metre label {i}',str(i),(s,-1.05,-.018),.125,'test_asphalt')
    b.paint_rect('Arming stripe',layout.AEB_GATE,0.,.045,1.34,'amber')
    for lane in (-1,1):
        y=lane*layout.LANE_CENTER
        for offset in (-.23,.23):
            b.paint_rect('Target markings',layout.AEB_TARGET_REAR+.2,y+offset,.48,.022,'amber')
    for s in (.32,2.4,11.8,13.7):
        b.box('Instrumentation post',(s,-1.12,.16),(.045,.049,.35),'equipment',.008)
        b.box('Amber status light',(s,-1.12,.32),(.078,.078,.052),'amber',.012)
        b.box('Sensor station',(s,-1.2,.128),(.16,.16,.24),'test_asphalt',.02)
    for side in (-1,1):
        for i in range(19):
            b.box('Safety marker',(-.52+i*.81,side*2.82,.025),(.44,.08,.12),'amber' if i%2==0 else 'test_asphalt',.016)
    b.box('Control bay',(10.2,2.0,.57),(3.85,1.18,1.18),'brick',.04)
    b.box('Control bay roof',(10.2,2.0,1.18),(4.02,1.36,.10),'test_asphalt',.024)
    b.box('Observation visor',(10.22,1.393,.79),(3.15,.06,.31),'test_asphalt',.020)
    for i in range(4):
        b.box('Bay window divider',(8.88+i*.88,1.351,.79),(.046,.022,.355),'warm_stone',.003)
    b.text('Control lettering','BRAKING CONTROL',(10.2,1.325,.985),.12,'test_cream',rotation=(math.pi/2,0,0))
    for i in range(4):
        b.box('Test case',(3.1+.44*i,1.92,.16),(.31,.46,.34),'equipment',.032)
        b.box('Case handle',(3.1+.44*i,1.65,.18),(.11,.058,.035),'amber',.008)
    b.sign(1.16,1.65,'CARLAB / AEB','BRAKING LAB',0.,.88)
    return (14,-13,11),(7,0.,0.),39


def zone_assets():
    b.clear()
    module_palette()
    cone=b.empty('ConeTarget',(0,0,0))
    _,_,length,width,height=layout.WORK_ZONES[0]
    b.box('Cone base',(0,0,.017),(length,width,.034),'test_asphalt',.018,cone)
    for radius,top,bottom,name in ((.081,.12,.034,'orange'),(.058,.16,.12,'line_white'),(.040,.206,.16,'orange'),
                                      (.031,.241,.206,'line_white'),(.022,height,.241,'orange')):
        bpy.ops.mesh.primitive_cone_add(vertices=20,radius1=radius,radius2=radius*.60,depth=top-bottom,
                                        location=(0,0,(top+bottom)/2))
        b.finish(bpy.context.object,'Work cone stripe',name,cone)
    _,_,length,width,height=layout.WORK_ZONES[1]
    barrier=b.empty('BarrierTarget',(0,0,0))
    b.box('Road closure board',(0,0,height*.67),(length*.44,width,height*.65),'amber',.011,barrier)
    for i,sign in enumerate((-1,1)):
        y=sign*width*.35
        b.box('Retractable barrier foot',(0,y,.028),(length,.043,.056),'test_asphalt',.008,barrier)
        b.box('Barrier upright',(0,y,.102),(.07,.028,.196),'test_asphalt',.006,barrier)
    for side in (-1,1):
        for i in range(5):
            stripe=b.box('Reflective white chevron',(side*length*.226,(i-2)*width*.18,height*.65),
                         (.004,.027,.125),'line_white',.002,barrier)
            stripe.rotation_euler.x=.38
    signs=[]
    for idx,(kind,panel,caption) in enumerate((('zone_entry','amber','START'),('zone_exit','steel_blue','END'))):
        root=b.empty(kind,(0,0,0))
        b.box('Work zone sign footing',(0,0,.014),(.09,.095,.028),'test_asphalt',.006,root)
        b.box('Work zone sign post',(0,0,.108),(.020,.021,.20),'equipment',.003,root)
        b.box('Work zone sign face',(-.007,0,.202),(.022,.177,.121),panel,.008,root)
        b.text('Work zone sign lettering',caption,(-.020,0,.204),.031,'line_white',
               rotation=(math.pi/2,0,-math.pi/2)).parent=root
        b.box('Shoulder delineator',(0,.082,.004),(.063,.090,.008),panel,.003,root)
        root.location.x=.90+idx*.45
        signs.append((root,'workzone_'+kind))
    barrier.location.x=.45
    b.save_source('workzone')
    for actor,name in [(cone,'workzone_cone'),(barrier,'workzone_barrier'),*signs]:
        actor.location.x=0.
        bpy.ops.object.select_all(action='DESELECT')
        actor.select_set(True)
        for obj in actor.children_recursive:
            obj.select_set(True)
        bpy.ops.export_scene.gltf(filepath=str(b.OUT/f'{name}.glb'),export_format='GLB',use_selection=True,
                                  export_apply=True,export_yup=True,export_extras=True)


def main():
    acc_only='--only-acc' in sys.argv
    scenes=(('riverside',river),) if acc_only else (('riverside',river),('braking_lab',lab))
    for name,create in scenes:
        b.clear()
        module_palette()
        location,target,lens=create()
        b.configure_scene()
        b.view_camera(location,target,lens)
        b.save_source(name)
        b.optimize_static(name)
        b.export(name)
        hero=b.append_car()
        if name=='riverside':
            x,y,yaw=circuit.sample_lane(9.35)
            hero.location=(x,y,0.)
            hero.rotation_euler.z=yaw
        else:
            hero.location=(3.1,layout.LANE_CENTER,0.)
        follower=b.append_car()
        if name=='riverside':
            x,y,yaw=circuit.sample_lane(10.62)
            follower.location=(x,y,0.)
            follower.rotation_euler.z=yaw
        else:
            follower.location=(layout.AEB_TARGET_REAR+.07,layout.LANE_CENTER,0.)
        for obj in follower.children_recursive:
            if obj.type=='MESH':
                for slot in obj.material_slots:
                    if slot.material and slot.material.name in ('teal','teal_dark'):
                        slot.link='OBJECT'
                        slot.material=b.M['amber' if slot.material.name=='teal' else 'warm_stone']
        b.render(b.OUT/f'{name}-preview.png',1600,900)
    if not acc_only:
        zone_assets()
    meta={name:layout.layout_metadata(name) for name in ('riverside','braking_lab')}
    meta['work_zones']=layout.WORK_ZONES
    (b.OUT/'adas-metadata.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':
    main()
