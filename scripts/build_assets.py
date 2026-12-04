"""Author the simulator's original Blender scenes and optimized glTF assets.

Run: blender --background --python scripts/build_assets.py
All geometry is authored in metres with Blender Z up. No downloaded assets,
textures, fonts or external Blender add-ons are required.
"""
from __future__ import annotations

import bpy
import math
import random
import json
import sys
import importlib.util
from pathlib import Path
from mathutils import Vector

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'frontend' / 'public' / 'assets'
SOURCE = ROOT / 'assets-source'
OUT.mkdir(parents=True, exist_ok=True)
SOURCE.mkdir(parents=True, exist_ok=True)
random.seed(29)
M = {}
_track_geometry = None


def track_geometry():
    """Load the stdlib-only geometry without importing the student's SDK."""
    global _track_geometry
    if _track_geometry is None:
        spec = importlib.util.spec_from_file_location('shared_track_geometry', ROOT/'backend'/'smartcar_sim'/'track.py')
        _track_geometry = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = _track_geometry
        spec.loader.exec_module(_track_geometry)
    return _track_geometry
# Road contact remains exactly at the simulation ground height. The old source
# placed BOTH the full concrete slab and the lawn top at z=0; those large
# coplanar faces caused the map to shimmer as the orbit camera moved.
ROAD_Z = 0.0
LAWN_Z = -.030
BASE_Z = -.060
PAINT_Z = .0012
BAY_FILL_Z = .0006
WALKWAY_Z = .035
CURB_Z = .060


def material(name, color, roughness=.6, metallic=0, emission=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    node = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    node.inputs['Base Color'].default_value = (*color, 1)
    node.inputs['Roughness'].default_value = roughness
    node.inputs['Metallic'].default_value = metallic
    if emission:
        node.inputs['Emission Color'].default_value = (*color, 1)
        node.inputs['Emission Strength'].default_value = emission
    mat.diffuse_color = (*color, 1)
    # All assets are opaque. Glass is an opaque, dark instrument-glass finish,
    # not a blended overlay; this avoids depth-order dependence in the viewer.
    node.inputs['Alpha'].default_value = 1.0
    if hasattr(mat, 'use_backface_culling'):
        mat.use_backface_culling = True
    M[name] = mat
    return mat


def palette():
    M.clear()
    colors = {
        'asphalt': ((.066, .087, .103), .94, 0),
        'line_white': ((.94, .96, .94), .8, 0),
        'concrete': ((.44, .51, .50), .86, 0),
        'stone_light': ((.75, .79, .74), .8, 0),
        'path': ((.29, .35, .34), .92, 0),
        'soil': ((.11, .16, .105), 1, 0),
        'lawn': ((.18, .32, .19), 1, 0),
        'lawn_light': ((.27, .43, .23), 1, 0),
        'leaf_dark': ((.055, .19, .12), .93, 0),
        'leaf_mid': ((.105, .32, .18), .9, 0),
        'leaf_light': ((.30, .45, .22), .9, 0),
        'trunk': ((.20, .13, .075), .93, 0),
        'teal': ((.025, .37, .35), .3, .35),
        'teal_dark': ((.014, .105, .12), .32, .2),
        'orange': ((1.0, .30, .075), .45, .15),
        'copper': ((.55, .27, .115), .38, .55),
        'ivory': ((.84, .86, .78), .7, .1),
        'glass': ((.035, .13, .17), .15, .55),
        'steel': ((.18, .24, .27), .35, .65),
        'silver': ((.58, .67, .68), .27, .8),
        'rubber': ((.012, .018, .024), .88, .0),
        'black': ((.018, .028, .035), .55, .2),
        'solar': ((.026, .075, .14), .32, .45),
        'water': ((.035, .24, .26), .18, .4),
        'bay_fill': ((.085, .23, .22), .88, 0),
    }
    for name, (color, rough, metal) in colors.items():
        material(name, color, rough, metal)
    material('lamp', (.95, .99, 1), .25, .1, 1.3)
    material('red_light', (.8, .035, .02), .3, .1, .7)
    material('lens', (.02, .30, .36), .15, .6)
    material('camera_led_off', (.04, .08, .09), .4, .1)


def clear():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    for datablocks in (bpy.data.meshes, bpy.data.curves, bpy.data.materials,
                       bpy.data.cameras, bpy.data.lights):
        for data in list(datablocks):
            if data.users == 0:
                datablocks.remove(data)
    palette()


def finish(obj, name, mat, parent=None):
    obj.name = name
    if mat:
        obj.data.materials.append(M[mat])
    if parent:
        obj.parent = parent
    return obj


def box(name, loc, size, mat, bevel=0, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = bpy.context.object
    obj.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        mod = obj.modifiers.new('Crafted edge', 'BEVEL')
        mod.width = bevel
        mod.segments = 2
        bpy.ops.object.modifier_apply(modifier=mod.name)
        for poly in obj.data.polygons:
            poly.use_smooth = True
        try:
            mod = obj.modifiers.new('Corner normals', 'WEIGHTED_NORMAL')
            bpy.ops.object.modifier_apply(modifier=mod.name)
        except RuntimeError:
            pass
    return finish(obj, name, mat, parent)


def cylinder(name, loc, radius, depth, mat, vertices=12, rotation=None, parent=None):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=loc)
    obj = bpy.context.object
    if rotation:
        obj.rotation_euler = rotation
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
    for p in obj.data.polygons:
        if len(p.vertices) == 4:
            p.use_smooth = True
    return finish(obj, name, mat, parent)


def ico(name, loc, scale, mat, subdiv=1):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=subdiv, radius=1, location=loc)
    obj = bpy.context.object
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(obj, name, mat)


def empty(name, loc=(0, 0, 0), parent=None):
    obj = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(obj)
    obj.location = loc
    obj.parent = parent
    return obj


def text(name, body, loc, size, mat='line_white', rotation=(0, 0, 0), align='CENTER'):
    curve = bpy.data.curves.new(name, 'FONT')
    curve.body = body
    curve.size = size
    curve.align_x = align
    curve.align_y = 'CENTER'
    curve.extrude = .001
    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = rotation
    curve.materials.append(M[mat])
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.convert(target='MESH')
    obj.select_set(False)
    return obj


def poly_mesh(name, verts, faces, mat):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(M[mat])
    return obj


def roundrect_points(offset=0, per_corner=40):
    # Center reference has half extents (6,4), R=2. Offset is outward.
    radius = 2 + offset
    pts = []
    for cx, cy, a0 in [(4, -2, -90), (4, 2, 0), (-4, 2, 90), (-4, -2, 180)]:
        for k in range(per_corner + 1):
            a = math.radians(a0 + 90 * k / per_corner)
            pts.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
    return pts


def ring(name, inner, outer, z, mat, per_corner=40, bottom=None):
    a, b = roundrect_points(inner, per_corner), roundrect_points(outer, per_corner)
    verts = [(x, y, z) for x, y in a + b]
    n = len(a)
    faces = [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
    if bottom is not None:
        top = list(verts)
        verts += [(x, y, bottom) for x, y, _ in top]
        faces += [tuple(v + 2*n for v in reversed(face)) for face in faces]
        for i in range(n):
            j = (i+1) % n
            faces.append((i, j, j+2*n, i+2*n))
            faces.append((i+n, i+3*n, j+3*n, j+n))
    return poly_mesh(name, verts, faces, mat)


def paint_rect(name, x, y, sx, sy, mat='line_white', z=PAINT_Z):
    # Paint has one upward-facing surface, no near-coplanar underside or bevel.
    return poly_mesh(name, [(x-sx/2,y-sy/2,z),(x+sx/2,y-sy/2,z),
                            (x+sx/2,y+sy/2,z),(x-sx/2,y+sy/2,z)],
                     [(0,1,2,3)], mat)


def tire_mesh(parent):
    # An actual annular tire, not a capped black cylinder behind a silver disk.
    # The rim aperture removes overlapping sidewall/hub faces entirely.
    profile=[(-.013,.030),(-.010,.0445),(.010,.0445),(.013,.030)]
    count=32
    verts=[(r*math.sin(i*2*math.pi/count),y,r*math.cos(i*2*math.pi/count))
           for y,r in profile for i in range(count)]
    faces=[]
    for j in range(len(profile)):
        k=(j+1)%len(profile)
        for i in range(count):
            nxt=(i+1)%count
            faces.append((j*count+i,j*count+nxt,k*count+nxt,k*count+i))
    obj=poly_mesh('Hollow rubber tire',verts,faces,'rubber')
    obj.parent=parent
    for face in obj.data.polygons:
        face.use_smooth=True
    return obj


def center_sample(s):
    # CCW, origin at (0,-4), heading +X. Length = 24+4*pi.
    lengths = [4, math.pi, 4, math.pi, 8, math.pi, 4, math.pi, 4]
    s %= sum(lengths)
    edges = [
        lambda q: (q, -4),
        lambda q: (4 + 2 * math.cos(-math.pi/2+q/2), -2 + 2 * math.sin(-math.pi/2+q/2)),
        lambda q: (6, -2+q),
        lambda q: (4+2*math.cos(q/2), 2+2*math.sin(q/2)),
        lambda q: (4-q, 4),
        lambda q: (-4+2*math.cos(math.pi/2+q/2), 2+2*math.sin(math.pi/2+q/2)),
        lambda q: (-6, 2-q),
        lambda q: (-4+2*math.cos(math.pi+q/2), -2+2*math.sin(math.pi+q/2)),
        lambda q: (-4+q, -4),
    ]
    for length, fn in zip(lengths, edges):
        if s <= length:
            return fn(s)
        s -= length
    return (0, -4)


def dashed_center():
    geometry = track_geometry()
    total = geometry.REFERENCE_LENGTH
    count = round(total/.48)
    for i in range(count):
        start = i * total / count
        verts = []
        for j in range(7):
            x,y,heading = geometry.sample_reference(start + j*.24/6)
            p = Vector((x,y))
            normal = Vector((-math.sin(heading), math.cos(heading))) * .014
            verts.extend([(p.x+normal.x, p.y+normal.y, PAINT_Z),
                          (p.x-normal.x, p.y-normal.y, PAINT_Z)])
        poly_mesh(f'Centre dash {i:02}', verts,
                  [(j*2, j*2+1, j*2+3, j*2+2) for j in range(6)], 'line_white')


def tree(x, y, size=1, seed=0):
    rng = random.Random(seed)
    cylinder('Tree trunk', (x, y, .38*size+LAWN_Z), .055*size, .76*size, 'trunk', 8)
    for i, (dx, dy, dz, s) in enumerate([(-.11, .03, .82, .38),(.17, .035, .91,.35),(0,-.12,1.08,.36),(0,.04,1.23,.29)]):
        ob = ico('Sculpted tree crown', (x+dx*size, y+dy*size, dz*size+LAWN_Z),
                 (s*size, s*.85*size, s*size), ['leaf_dark','leaf_mid','leaf_light'][i%3], 1)
        ob.rotation_euler.z = rng.uniform(-math.pi, math.pi)


def planter(x, y, sx=.9, sy=.65, scale=1):
    # Hollow rim rather than a full concrete top beneath an overlapping soil cap.
    box('Planter foundation', (x,y,.025), (sx,sy,.11), 'stone_light', .025)
    wall=.055
    for xx in [x-sx/2+wall/2,x+sx/2-wall/2]:
        box('Planter side', (xx,y,.12), (wall,sy,.08), 'stone_light', .012)
    for yy in [y-sy/2+wall/2,y+sy/2-wall/2]:
        box('Planter end', (x,yy,.12), (sx-2*wall,wall,.08), 'stone_light', .012)
    box('Planter earth', (x,y,.115), (sx-2*wall,sy-2*wall,.025), 'soil', .009)
    for i in range(3):
        ico('Ground cover', (x+(i-1)*sx*.25,y,.23), (sx*.23,sy*.35,.16), 'leaf_mid', 1)
    if scale:
        tree(x,y,scale,int(abs(x*17+y*31)*100))


def lamp(x, y, h=1.8, turn=0):
    cylinder('Light column base', (x,y,.02), .07,.10,'concrete',12)
    cylinder('Light column', (x,y,h*.5), .018,h,'steel',10)
    arm = box('Light cantilever', (x+.15*math.cos(turn),y+.15*math.sin(turn),h), (.36,.045,.045),'steel',.012)
    arm.rotation_euler.z = turn
    head = box('LED luminaire', (x+.28*math.cos(turn),y+.28*math.sin(turn),h-.02),(.19,.095,.035),'ivory',.015)
    head.rotation_euler.z = turn
    emit = box('LED panel', (x+.28*math.cos(turn),y+.28*math.sin(turn),h-.039),(.15,.07,.003),'lamp')
    emit.rotation_euler.z = turn


def bench(x, y, angle=0):
    root = empty('Campus bench', (x,y,0))
    root.rotation_euler.z = angle
    for xx in [-.25,.25]:
        box('Bench leg', (xx,0,.10),(.035,.25,.30),'steel',.006,root)
    for yy in [-.10,0,.10]:
        box('Bench slat',(0,yy,.25),(.66,.075,.025),'copper',.006,root)
    for zz in [.38,.46]:
        box('Bench back',(0,.14,zz),(.66,.025,.06),'copper',.006,root)


def sign(x,y,label,subtitle='',angle=0,scale=1):
    root = empty('Wayfinding signage',(x,y,0))
    # Build world-oriented sign, then parent while retaining local coordinates.
    for xx in [-.32,.32]:
        cylinder('Sign leg',(xx*scale,0,.35*scale),.018*scale,.78*scale,'steel',8,parent=root)
    box('Sign panel',(0,0,.70*scale),(.92*scale,.055*scale,.44*scale),'teal_dark',.025*scale,root)
    box('Sign orange edge',(-.44*scale,-.031*scale,.70*scale),(.025*scale,.007*scale,.38*scale),'orange',parent=root)
    ob = text('Sign main',label,(0,-.032*scale,.75*scale),.10*scale,rotation=(math.pi/2,0,0))
    ob.parent=root
    if subtitle:
        ob=text('Sign subtitle',subtitle,(0,-.033*scale,.60*scale),.045*scale,'stone_light',(math.pi/2,0,0))
        ob.parent=root
    root.rotation_euler.z=angle


def cone(x,y,scale=1):
    box('Cone foot',(x,y,.009*scale),(.105*scale,.105*scale,.018*scale),'rubber',.01*scale)
    bpy.ops.mesh.primitive_cone_add(vertices=12,radius1=.04*scale,radius2=.009*scale,depth=.14*scale,location=(x,y,.085*scale))
    finish(bpy.context.object,'Safety cone','orange')
    cylinder('Cone reflector',(x,y,.103*scale),.023*scale,.025*scale,'line_white',12)


def building(x,y,sx,sy,h,label='RESEARCH / 01',angle=0):
    root=empty('Campus architecture',(x,y,0))
    root.rotation_euler.z=angle
    box('Foundation',(0,0,.015),(sx+.12,sy+.12,.13),'concrete',.025,root)
    box('Pavilion shell',(0,0,h*.5+.08),(sx,sy,h),'ivory',.04,root)
    box('Glazed front',(0,-sy/2-.012,h*.47),(.87*sx,.022,.54*h),'glass',.008,root)
    for xx in [-.4*sx,-.2*sx,0,.2*sx,.4*sx]:
        box('Facade mullion',(xx,-sy/2-.03,h*.47),(.022,.035,h*.56),'steel',parent=root)
    box('Feature canopy',(0,-sy*.2,h+.11),(sx+.18,sy*.85,.085),'teal_dark',.02,root)
    box('Roof fascia',(0,0,h+.07),(sx+.12,sy+.12,.06),'teal',.018,root)
    for i in range(8):
        xx=(i-3.5)*sx/8.5
        box('Solar roof panel',(xx,.04,h+.12),(sx/9,.42*sy,.022),'solar',.005,root)
    for i in range(7):
        xx=sx*.52
        yy=(i-3)*sy/8
        box('Copper sunshade',(xx,yy,h*.53),(.07,.035,h*.88),'copper',.007,root)
    ob=text('Pavilion name',label,(0,-sy/2-.043,h*.88),.075,'teal_dark',(math.pi/2,0,0))
    ob.parent=root


def optimize_static(prefix='World'):
    # Bake transforms, then batch environment geometry by material. This keeps
    # the browser scenes below 35 draw calls rather than hundreds of objects.
    bpy.context.view_layer.update()
    groups={}
    for obj in list(bpy.context.scene.objects):
        if obj.type!='MESH':
            continue
        if len(obj.data.materials)!=1:
            continue
        groups.setdefault(obj.data.materials[0].name,[]).append(obj)
    for mat, objects in groups.items():
        if len(objects)==1:
            objects[0].name=f'{prefix}_{mat}'
            continue
        bpy.ops.object.select_all(action='DESELECT')
        for obj in objects:
            obj.select_set(True)
        bpy.context.view_layer.objects.active=objects[0]
        bpy.ops.object.join()
        obj=bpy.context.object
        world=obj.matrix_world.copy()
        obj.parent=None
        obj.matrix_world=world
        bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
        obj.name=f'{prefix}_{mat}'
    for obj in list(bpy.context.scene.objects):
        if obj.type=='EMPTY' and not obj.children:
            bpy.data.objects.remove(obj,do_unlink=True)


def configure_scene():
    scene=bpy.context.scene
    for engine in ['BLENDER_EEVEE','BLENDER_EEVEE_NEXT']:
        try:
            scene.render.engine=engine
            break
        except TypeError:
            pass
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'
    scene.render.film_transparent=False
    scene.world.use_nodes=True
    bg=next(n for n in scene.world.node_tree.nodes if n.type=='BACKGROUND')
    bg.inputs['Color'].default_value=(.42,.56,.65,1)
    bg.inputs['Strength'].default_value=.5
    scene.view_settings.view_transform='AgX'
    try:
        scene.view_settings.look='AgX - Medium High Contrast'
    except TypeError:
        pass
    bpy.ops.object.light_add(type='SUN', location=(0,0,10))
    sun=bpy.context.object
    sun.name='Architectural sun'
    sun.rotation_euler=(math.radians(25),math.radians(-30),math.radians(-25))
    sun.data.energy=3.2
    sun.data.angle=math.radians(10)
    bpy.ops.object.light_add(type='AREA', location=(0,-2,8))
    fill=bpy.context.object
    fill.name='Soft skylight'
    fill.data.energy=600
    fill.data.shape='DISK'
    fill.data.size=10


def view_camera(location,target,lens=45):
    bpy.ops.object.camera_add(location=location)
    cam=bpy.context.object
    cam.name='Presentation camera'
    direction=Vector(target)-cam.location
    cam.rotation_euler=direction.to_track_quat('-Z','Y').to_euler()
    cam.data.type='PERSP'
    cam.data.lens=lens
    cam.data.clip_start=.01
    cam.data.clip_end=150
    bpy.context.scene.camera=cam
    return cam


def export(name):
    bpy.ops.object.select_all(action='DESELECT')
    for obj in bpy.context.scene.objects:
        if obj.type in {'MESH','EMPTY'}:
            obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(OUT/f'{name}.glb'), export_format='GLB',
        use_selection=True, export_apply=True, export_cameras=False, export_lights=False,
        export_yup=True, export_materials='EXPORT', export_extras=True)


def save_source(name):
    bpy.ops.wm.save_as_mainfile(filepath=str(SOURCE/f'{name}.blend'))


def optimize_car():
    groups={}
    for obj in bpy.context.scene.objects:
        if obj.type=='MESH' and len(obj.data.materials)==1:
            groups.setdefault((obj.parent,obj.data.materials[0]),[]).append(obj)
    for (parent,mat),objects in groups.items():
        if len(objects)<2:
            continue
        bpy.ops.object.select_all(action='DESELECT')
        for obj in objects:
            obj.select_set(True)
        bpy.context.view_layer.objects.active=objects[0]
        bpy.ops.object.join()
        obj=bpy.context.object
        bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
        obj.name=f'{parent.name if parent else "Car"}_{mat.name}'


def render(path,width=1800,height=1100):
    scene=bpy.context.scene
    scene.render.resolution_x=width
    scene.render.resolution_y=height
    scene.render.filepath=str(path)
    bpy.ops.render.render(write_still=True)


def make_car():
    root=empty('TeachingCar')
    root['dimensions_m']=[.40,.22,.21]
    root['rear_axle_origin']=True
    root['wheelbase_m']=.26
    box('Underbody',(.13,0,.058),(.38,.172,.038),'black',.012,root)
    chassis=box('Teal chassis',(.13,0,.096),(.40,.178,.064),'teal',.022,root)
    # Recess real sockets into the front and rear shell. A flush transducer
    # placed on an uncut shell would share the same face and shimmer/vanish.
    for socket_x in [.325,-.065]:
        cutter=box('Temporary sensor socket',(socket_x,0,.096),(.040,.051,.033),None)
        modifier=chassis.modifiers.new('Recessed sensor socket','BOOLEAN')
        modifier.operation='DIFFERENCE'
        modifier.solver='EXACT'
        modifier.object=cutter
        bpy.context.view_layer.objects.active=chassis
        bpy.ops.object.modifier_apply(modifier=modifier.name)
        bpy.data.objects.remove(cutter,do_unlink=True)
    box('Front orange bumper',(.327,0,.074),(.006,.167,.020),'orange',.002,root)
    box('Rear orange bumper',(-.067,0,.074),(.006,.167,.020),'orange',.002,root)
    box('Upper deck',(.122,0,.136),(.255,.16,.024),'ivory',.009,root)
    box('Electronics canopy',(.112,0,.159),(.18,.142,.041),'teal_dark',.012,root)
    box('Top instrument glass',(.112,0,.183),(.146,.115,.009),'glass',.008,root)
    box('Deck stripe',(.112,-.061,.19),(.12,.009,.003),'orange',.002,root)
    for xx in [.055,.17]:
        for yy in [-.064,.064]:
            cylinder('Deck bolt',(xx,yy,.187),.003,.006,'silver',8,parent=root)
    # Deck fins and sensor electronics give a recognizable teaching robot form.
    for i in range(6):
        box('Cooling fin',(.036+i*.012,.0,.191),(.005,.075,.004),'steel',.001,root)
    for side in [-1,1]:
        box('Side orange livery',(.13,side*.091,.113),(.20,.004,.009),'orange',.002,root)
        box('Side rail',(.13,side*.096,.13),(.22,.009,.009),'silver',.003,root)
        for xx in [.035,.225]:
            cylinder('Rail mount',(xx,side*.083,.12),.005,.025,'steel',10,parent=root)
    for axle,xx in [('f',.26),('r',0)]:
        cylinder('Axle',(xx,0,.045),.012,.19,'steel',12,rotation=(math.pi/2,0,0),parent=root)
        for side,yy in [('l',.096),('r',-.096)]:
            pivot=empty(f'steer_{axle}{side}',(xx,yy,.045),root) if axle=='f' else None
            spin=empty(f'wheel_{axle}{side}',(0,0,0) if pivot else (xx,yy,.045),pivot or root)
            tire_mesh(spin)
            signside=1 if yy>0 else -1
            # Keep hub details inside the declared .22m total vehicle width.
            cylinder('Wheel rim',(0,signside*.012,0),.029,.002,'silver',24,(math.pi/2,0,0),spin)
            cylinder('Wheel center',(0,signside*.013,0),.013,.0006,'teal_dark',20,(math.pi/2,0,0),spin)
            cylinder('Wheel lock',(0,signside*.0133,0),.006,.0006,'orange',12,(math.pi/2,0,0),spin)
            for spoke in range(5):
                a=spoke*2*math.pi/5
                ob=box('Rim spoke',(.018*math.sin(a),signside*.0134,.018*math.cos(a)),(.005,.0004,.018),'black',.00015,spin)
                ob.rotation_euler.y=a
            for tread in range(16):
                a=tread*2*math.pi/16
                ob=box('Tire tread',(.0445*math.sin(a),0,.0445*math.cos(a)),(.0045,.023,.001),'rubber',.0003,spin)
                ob.rotation_euler.y=a
    for which,xx,signx in [('front',.30,1),('rear',-.055,-1)]:
        cylinder('Camera mast',(xx,0,.145),.009,.07,'silver',12,parent=root)
        node=empty(f'camera_{which}',(xx,0,.18),root)
        box('Camera body',(0,0,0),(.027,.043,.027),'black',.005,node)
        cylinder('Optical lens',(signx*.016,0,0),.010,.008,'silver',20,(0,math.pi/2,0),node)
        cylinder('Optical glass',(signx*.021,0,0),.0075,.003,'lens',20,(0,math.pi/2,0),node)
        led=box(f'camera_led_{which}',(signx*.015,-.015,.007),(.003,.004,.004),'camera_led_off',.001,node)
    # Explicit capture origins align with the runtime camera placement beyond
    # the lens face; these empty calibration nodes add no rendered guide lines.
    empty('camera_optical_front',(.335,0,.18),root)
    empty('camera_optical_rear',(-.085,0,.18),root)
    for yy in [-.055,.055]:
        box('Headlight',(.329,yy,.112),(.002,.028,.012),'lamp',.001,root)
        box('Rear light',(-.069,yy,.112),(.002,.026,.009),'red_light',.001,root)
    # Four recognisable two-transducer ultrasonic modules now match the actual
    # front/rear/left/right measurement mounts used by the simulation backend.
    for name,xx,yy,heading in [('front',.33,0,0),('rear',-.07,0,math.pi),
                               ('left',.13,.11,math.pi/2),('right',.13,-.11,-math.pi/2)]:
        sensor=empty(f'ultrasonic_{name}',(xx,yy,.096),root)
        sensor.rotation_euler.z=heading
        box('Ultrasonic faceplate',(-.005,0,0),(.006,.049,.026),'teal_dark',.004,sensor)
        for cross in [-.013,.013]:
            cylinder('Ultrasonic transducer',(-.003,cross,0),.0085,.006,'silver',20,(0,math.pi/2,0),sensor)
            cylinder('Ultrasonic diaphragm',(.0002,cross,0),.0056,.0005,'black',16,(0,math.pi/2,0),sensor)
    # Tiny faceplate number: native text is converted into geometry, no font file.
    ob=text('Vehicle ID','01',(.20,.0,.188),.028,'line_white')
    ob.parent=root
    return root


def route_ribbon(name, left, right, z, mat, bottom=None, geometry=None):
    """Sweep exact shared normals; left > right gives upward top polygons."""
    geometry = geometry or track_geometry()
    a, b = geometry.offset_points(left), geometry.offset_points(right)
    n = len(a)
    verts = [(x,y,z) for x,y in a+b]
    faces = [(i,i+n,(i+1)%n+n,(i+1)%n) for i in range(n)]
    if bottom is not None:
        verts += [(x,y,bottom) for x,y,_ in list(verts)]
        faces += [tuple(v+2*n for v in reversed(face)) for face in list(faces)]
        for i in range(n):
            j=(i+1)%n
            faces.extend([(i,j,j+2*n,i+2*n),(i+n,i+3*n,j+3*n,j+n)])
    obj = poly_mesh(name,verts,faces,mat)
    obj['shared_normal_offsets_m'] = [left,right]
    return obj


def timing_gate():
    for yy in [-5.30,-2.70]:
        box('Timing gantry footing',(-.12,yy,.045),(.30,.23,.12),'concrete',.025)
        box('Timing gantry column',(-.12,yy,.60),(.075,.075,1.14),'teal_dark',.012)
        box('Gantry orange accent',(-.160,yy,.72),(.008,.045,.48),'orange',.003)
    box('Timing gantry beam',(-.12,-4.0,1.20),(.10,2.73,.15),'teal_dark',.018)
    for yy in [-4.75,-4.45,-4.15,-3.85,-3.55,-3.25]:
        box('Gantry indicator',(-.176,yy,1.19),(.008,.13,.026),'lamp',.005)
    # Side face is visible from the approaching straight, never on the road.
    label=text('Timing gantry title','START / FINISH',(-.177,-4.,1.235),.095,
               'ivory',(math.pi/2,0,-math.pi/2))
    label.rotation_euler.z=-math.pi/2


def observation_shelter(x,y):
    box('Observation deck',(x,y,.015),(1.25,1.45,.09),'stone_light',.025)
    for dx in [-.51,.51]:
        for dy in [-.61,.61]:
            cylinder('Observation post',(x+dx,y+dy,.55),.022,1.0,'steel',10)
    box('Observation canopy',(x,y,1.075),(1.40,1.58,.08),'teal_dark',.025)
    box('Observation copper fascia',(x,y-.792,1.07),(1.35,.018,.045),'copper',.008)
    for dx in [-.28,0,.28]:
        box('Observation solar strip',(x+dx,y,1.12),(.22,1.10,.018),'solar',.005)
    bench(x,y+.28,0)
    sign(x,y-.49,'OBSERVE','TELEMETRY / 04',0,.44)


def maintenance_station(x,y):
    box('Service apron',(x,y,.015),(1.70,1.0,.09),'stone_light',.018)
    for dx in [-.68,.68]:
        for dy in [-.36,.36]:
            cylinder('Service shelter post',(x+dx,y+dy,.48),.018,.86,'steel',8)
    box('Service shelter roof',(x,y,.95),(1.78,1.08,.065),'teal',.018)
    for dx in [-.39,.36]:
        box('Battery service cabinet',(x+dx,y+.22,.27),(.43,.28,.45),'ivory',.024)
        box('Cabinet instrumentation',(x+dx,y+.072,.32),(.28,.012,.16),'glass',.012)
        box('Cabinet status lamp',(x+dx+.10,y+.064,.18),(.03,.007,.025),'lamp',.003)
    for dx in [-.58,0,.58]:
        paint_rect('Service floor stripe',x+dx,y-.22,.027,.33,'orange',z=.061)
    label=text('Service station label','SERVICE / CHARGE',(x,y-.547,.88),.085,
               'ivory',(math.pi/2,0,0))


def chevron_board(x,y,heading,label):
    root=empty('Curve direction marker '+label,(x,y,0))
    root.rotation_euler.z=heading
    cylinder('Curve marker post',(0,0,.28),.017,.62,'steel',8,parent=root)
    box('Curve marker panel',(0,0,.52),(.045,.47,.26),'teal_dark',.015,root)
    for side in [-1,1]:
        for cy in [-.14,.0,.14]:
            # Orange three-chevron pattern, authored as embedded flat faces.
            xx=side*.023
            points=[(xx,cy-.045,.445),(xx,cy+.035,.52),(xx,cy-.045,.595),
                    (xx,cy-.020,.595),(xx,cy+.060,.52),(xx,cy-.020,.445)]
            face=(0,1,2,3,4,5)
            ob=poly_mesh('Orange curve chevron',points,[face if side>0 else tuple(reversed(face))],'orange')
            ob.parent=root


def track_obstacle(item):
    """The exact same AABB is rendered, collided with and sensed by sonar."""
    xmin,xmax,ymin,ymax=item['box']
    h=item['height_m']
    x,y=(xmin+xmax)/2,(ymin+ymax)/2
    sx,sy=xmax-xmin,ymax-ymin
    if item['type']=='cone':
        corners=[(xmin,ymin),(xmax,ymin),(xmax,ymax),(xmin,ymax)]
        verts=[(xx,yy,z) for z in [0.,.018] for xx,yy in corners]
        faces=[(3,2,1,0),(4,5,6,7)]+[(i,(i+1)%4,(i+1)%4+4,i+4) for i in range(4)]
        material_indices=[0]*len(faces)
        levels=[.019,.105,.143,h]
        count=16
        for z in levels:
            radius=.052+(.010-.052)*(z-.019)/(h-.019)
            verts.extend((x+radius*math.cos(i*2*math.pi/count),
                          y+radius*math.sin(i*2*math.pi/count),z) for i in range(count))
        for j in range(len(levels)-1):
            for i in range(count):
                ni=(i+1)%count
                faces.append((8+j*count+i,8+j*count+ni,8+(j+1)*count+ni,8+(j+1)*count+i))
                material_indices.append(2 if j==1 else 1)
        faces.extend([tuple(8+i for i in reversed(range(count))),
                      tuple(8+(len(levels)-1)*count+i for i in range(count))])
        material_indices.extend([1,1])
        root=poly_mesh(item['name'],verts,faces,'rubber')
        root.data.materials.append(M['orange'])
        root.data.materials.append(M['line_white'])
        for face,material_index in zip(root.data.polygons,material_indices):
            face.material_index=material_index
    else:
        # Bright safety-orange solids stay inside their authoritative AABB.
        root=box(item['name'],(x,y,h/2),(sx,sy,h),'orange',.006)
    root['collision_box_m']=list(item['box'])
    root['sensor_height_m']=h
    root['obstacle_type']=item['type']
    return root


def make_track():
    geometry = track_geometry()
    box('Architectural terrain slab',(0,0,BASE_Z-.17),(18.8,14.4,.34),'concrete',.12)
    box('Green campus ground',(0,0,LAWN_Z-.025),(18.3,13.9,.05),'lawn',.020)
    road = route_ribbon('Continuous road',.60,-.60,ROAD_Z,'asphalt',bottom=-.045)
    road['track_geometry'] = json.dumps(geometry.metadata(),sort_keys=True)
    route_ribbon('Inner white boundary',.615,.585,PAINT_Z,'line_white')
    route_ribbon('Outer white boundary',-.585,-.615,PAINT_Z,'line_white')
    dashed_center()
    # Slim landscaped edging beyond the drivable surface.
    route_ribbon('Outer stone curb',-.68,-.79,CURB_Z,'stone_light',bottom=-.035)
    route_ribbon('Inner stone curb',.79,.68,CURB_Z,'stone_light',bottom=-.035)
    route_ribbon('Outer perimeter path',-.82,-1.10,WALKWAY_Z,'path',bottom=-.035)
    route_ribbon('Inner pedestrian path',1.10,.82,WALKWAY_Z,'path',bottom=-.035)
    # Drainage grate strips without texture dependencies.
    for xx in [-3,-1,1,3]:
        for yy in [-4.66]:
            box('Drain channel',(xx,yy,-.012),(.24,.045,.012),'steel')
            for k in range(6):
                paint_rect('Drain slit',xx-.10+k*.04,yy,.014,.038,'black',z=-.005)
    # Painted starting gate across the lanes, outside the primary lane detector ROI.
    for i in range(12):
        for row in range(2):
            if (i+row)%2==0:
                paint_rect('Start checker',-.15+row*.075,-4.55+i*.10,.075,.10)
    # The infield leaves a genuine clearance to the inward S-bend and its path.
    box('Central plaza',(-.6,-.1,-.0025),(4.5,2.4,.075),'stone_light',.025)
    building(-.75,.0,2.35,1.08,1.0,'SMARTCAR / CONTROL')
    box('Entry paving',(-.75,-.9,.039),(2.4,.40,.008),'path',.002)
    for xx in [-1.5,-.75,0]:
        box('Entry step',(xx,-.85,.048),(.66,.28,.010),'concrete',.003)
    sign(1.85,-.6,'DRIVE LAB','PERCEPTION / CONTROL',math.pi/2,.62)
    for xx in [-2.35,1.3]:
        planter(xx,.25,.50,.55,.65)
    bench(-2.0,-1.0,0)
    bench(.55,-1.0,0)
    # Circular rain garden with an abstract telemetry sculpture.
    cylinder('Rain garden rim',(3.15,.65,.05),.55,.10,'stone_light',40)
    cylinder('Rain garden water',(3.15,.65,.108),.49,.015,'water',40)
    for zz in [.28,.50,.72]:
        ob=box('Signal sculpture',(3.15,.65,zz),(.18,.18,.16),'copper',.015)
        ob.rotation_euler.z=zz*2
    # Tree avenues and clipped garden patches frame the full course.
    for i,xx in enumerate([-7.5,-5.7,-3.5,-1.3,1.2,3.7,5.8,7.5]):
        for yy in [-6.1,6.0]:
            planter(xx,yy,.90,.75,.95+(i%3)*.06)
    for yy in [-3.4,-.7,2.1]:
        for xx in [-8.0,8.0]:
            tree(xx,yy,1.1,int((xx+10)*20+yy*9))
    for xx,yy,turn in [(-3,-5.45,math.pi/2),(3,-5.45,math.pi/2),(-3,5.45,-math.pi/2),(3,5.45,-math.pi/2),(-7.42,0,0),(7.42,0,math.pi)]:
        lamp(xx,yy,1.9,turn)
    building(-6.8,5.4,1.5,1.05,1.35,'VISION / 02',-.12)
    building(6.7,5.3,1.7,1.1,1.65,'MOTION / 03',.12)
    # Field infrastructure gives each section a recognisable visual identity.
    timing_gate()
    observation_shelter(-3.25,.0)
    maintenance_station(3.05,-1.25)
    sign(0,5.15,'03 / S-CURVE','STEER / RECOVER / OBSERVE',0,.88)
    sign(7.35,.7,'02 / COMPOUND','VARIABLE CURVATURE',math.pi/2,.68)
    sign(-7.35,-.7,'04 / RETURN','CONTINUOUS STEERING',-math.pi/2,.68)
    sign(-2.5,-5.35,'01 / START','CAMERA / CONTROL LOOP',0,.70)
    for station,label in [(6.5,'02'),(16.,'03'),(25.,'04')]:
        x,y,heading = geometry.sample_reference(station,-1.46)
        chevron_board(x,y,heading,label)
    for item in geometry.TRACK_OBSTACLES:
        track_obstacle(item)
    # Boundary lettering and refined edge strip make an attractive presentation.
    box('Campus branding plinth',(0,-6.78,-.032),(5.6,.78,.076),'teal_dark',.012)
    text('Campus wordmark','SMARTCAR PROVING GROUND',(0,-6.60,.0072),.23,'ivory')
    text('Campus caption','AUTONOMOUS SYSTEMS  /  LEARN BY DRIVING',(0,-6.95,.0072),.09,'stone_light')
    for xx in [-8.55,8.55]:
        box('Copper campus edge',(xx,0,-.020),(.025,12.7,.02),'copper')


def parked_car(x,y,color='teal_dark'):
    # Footprint exactly matches backend static blockers: .35 x .65m.
    box('Parked obstacle body',(x,y,.15),(.35,.65,.19),color,.055)
    box('Parked obstacle cabin',(x,y-.015,.26),(.28,.35,.10),'glass',.035)
    box('Parked obstacle roof',(x,y-.025,.32),(.25,.27,.025),color,.02)
    for yy in [-.20,.20]:
        for xx in [-.17,.17]:
            cylinder('Parked obstacle wheel',(x+xx,y+yy,.075),.075,.025,'rubber',16,(0,math.pi/2,0))
    for xx in [-.11,.11]:
        box('Parked rear light',(x+xx,y-.327,.17),(.06,.003,.025),'red_light',.005)
        box('Parked headlight',(x+xx,y+.327,.17),(.06,.003,.025),'lamp',.005)


def make_parking():
    box('Parking terrain slab',(0,0,BASE_Z-.13),(8.4,7.4,.26),'concrete',.09)
    box('Parking campus ground',(0,0,LAWN_Z-.025),(8.0,7.0,.05),'lawn',.020)
    box('Parking paved apron',(0,-.15,-.0225),(7,2.7,.045),'asphalt',.006)
    # A colored bay is visible in the 3D overview but still has crisp white edges.
    paint_rect('Goal bay inset',0,-.90,.38,.69,'bay_fill',z=BAY_FILL_Z)
    for xx in [-.20,.20]:
        paint_rect('Goal bay side',xx,-.90,.018,.70)
    paint_rect('Goal bay back',0,-1.25,.418,.018)
    # Neighbour bays around actual rectangular collision blockers.
    for xx in [-.8,-.4,.4,.8]:
        paint_rect('Neighbour bay marking',xx,-.9,.018,.70)
    for xx in [-.6,.6]:
        paint_rect('Neighbour bay back',xx,-1.25,.40,.018)
        parked_car(xx,-.9,'teal_dark' if xx<0 else 'ivory')
    # Wheel stop is behind the goal bay and outside its required vehicle footprint.
    for xx in [-.13,.13]:
        box('Target bay wheel stop',(xx,-1.31,.035),(.11,.055,.07),'concrete',.01)
    # Ground label lies outside the student car's target and does not occlude lines.
    text('Bay label','P',(0,-1.02,PAINT_Z),.15,'line_white')
    text('Parking area caption','REVERSE / PARK',(1.9,-1.42,PAINT_Z),.11,'stone_light')
    for xx in [-3.45,3.45]:
        paint_rect('Apron boundary',xx,-.15,.025,2.55)
    # Main signage faces the driving apron, with architectural backdrop.
    box('North walkway',(0,1.54,.0025),(7.6,.48,.065),'stone_light',.018)
    box('Rear walkway',(0,-1.65,.0025),(7.6,.30,.065),'stone_light',.018)
    for xx in [-2.8,-1.5,1.5,2.8]:
        planter(xx,2.13,.68,.65,.75)
        planter(xx,-2.2,.68,.65,.70)
    building(.0,2.65,2.35,1.0,.8,'PARKING / STUDIO')
    sign(-2.65,1.95,'PARK / 01','REVERSE MANOEUVRES',0,.72)
    sign(2.8,-1.95,'CONTROL','LOW-SPEED LAB',math.pi,.6)
    bench(-.9,1.75,math.pi)
    bench(.9,1.75,math.pi)
    for xx in [-3.35,3.35]:
        lamp(xx,1.8,1.5,-math.pi/2)
        lamp(xx,-1.8,1.5,math.pi/2)
    for xx,yy in [(-3.65,2.85),(3.65,2.85),(-3.65,-2.9),(3.65,-2.9)]:
        tree(xx,yy,.9,int((xx+5)*60+yy*30))
    for xx in [-1.7,1.7]:
        cone(xx,-1.44,.7)
    box('Parking branding plinth',(0,-3.25,-.032),(4.5,.65,.076),'teal_dark',.012)
    text('Parking campus wordmark','SMARTCAR / PARKING LAB',(0,-3.14,.0072),.15,'ivory')
    text('Parking caption','PLAN  /  OBSERVE  /  CONTROL',(0,-3.43,.0072),.075,'stone_light')


def append_car():
    with bpy.data.libraries.load(str(SOURCE/'car.blend'), link=False) as (source,target):
        target.objects=[name for name in source.objects if name not in {'Presentation camera','Architectural sun','Soft skylight'}]
    roots=[]
    for obj in target.objects:
        if obj:
            bpy.context.collection.objects.link(obj)
            if obj.name.startswith('TeachingCar'):
                roots.append(obj)
    return roots[0]


def main():
    only_track='--only-track' in sys.argv
    if not only_track:
        clear()
        make_car()
        configure_scene()
        # The studio presentation plane is added only after export and source save.
        view_camera((.78,-.80,.63),(.12,0,.11),55)
        save_source('car')
        optimize_car()
        export('car')
        box('Studio platform',(.13,0,-.018),(.9,.7,.032),'stone_light',.045)
        next(n for n in bpy.context.scene.world.node_tree.nodes if n.type=='BACKGROUND').inputs['Strength'].default_value=.65
        render(OUT/'car-preview.png',1400,1000)

    clear()
    make_track()
    configure_scene()
    view_camera((13,-16,19),(0,0,.1),44)
    save_source('track')
    optimize_static('Track')
    export('track')
    hero=append_car()
    hero.location=(2.7,-3.7,0)
    render(OUT/'promo.png',1800,1200)

    if not only_track:
        clear()
        make_parking()
        configure_scene()
        view_camera((5.2,-6.6,6.3),(0,-.1,.0),44)
        save_source('parking')
        optimize_static('Parking')
        export('parking')
        hero=append_car()
        hero.location=(1.1,0,0)
        render(OUT/'parking-preview.png',1600,1100)

    metadata={
        'authoring':'Blender 5.3 / procedural original assets',
        'units':'metres',
        'native_axes':{'x':'forward/east','y':'left/north','z':'up'},
        'gltf_to_sim':'Three position = (sim.x, sim.z, -sim.y); rotation.y = sim.yaw',
        'surface_layers_m':{'road':ROAD_Z,'lawn':LAWN_Z,'concrete_base':BASE_Z,
                             'road_paint':PAINT_Z,'parking_bay_fill':BAY_FILL_Z,
                             'walkway':WALKWAY_Z,'curb':CURB_Z},
        'surface_policy':'opaque materials; single-face road paint; no coplanar ground/lawn tops',
        'track':track_geometry().metadata(),
        'parking':{'goal_bay_center':[0,-.9], 'goal_bay_size':[.4,.7],
                   'goal_rear_axle':[0,-1.03,math.pi/2], 'start_rear_axle':[1.1,0,0],
                   'obstacles':[{'center':[x,-.9],'size':[.35,.65]} for x in [-.6,.6]]},
        'car':{'body_length':.4,'body_width':.22,'wheelbase':.26,'wheel_radius':.045,
               'body_x_extents':[-.07,.33], 'front_camera':[.30,0,.18], 'rear_camera':[-.055,0,.18],
               'front_capture_origin':[.335,0,.18],'rear_capture_origin':[-.085,0,.18],
               'ultrasonic_mounts':{'front':[.33,0,.096],'rear':[-.07,0,.096],
                                    'left':[.13,.11,.096],'right':[.13,-.11,.096]}},
        'files':{p.name:p.stat().st_size for p in OUT.iterdir() if p.suffix in ['.glb','.png']},
    }
    (OUT/'asset-metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    print('ASSETS_COMPLETE '+json.dumps(metadata,ensure_ascii=False))


if __name__=='__main__':
    main()
