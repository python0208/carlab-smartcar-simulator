"""Inspect actual Blender/GLB geometry after building; run in Blender background."""
import bpy
import json
import math
import struct
import importlib.util
from pathlib import Path
import numpy as np
from mathutils import Matrix, Quaternion, Vector

ROOT=Path(__file__).resolve().parent.parent
REPORT={'sources':{},'exports':{}}
spec=importlib.util.spec_from_file_location('shared_track_geometry',ROOT/'backend'/'smartcar_sim'/'track.py')
track=importlib.util.module_from_spec(spec)
spec.loader.exec_module(track)
REFERENCE=np.asarray(track.REFERENCE_POINTS,dtype=float)
REF_SEGMENTS=np.roll(REFERENCE,-1,axis=0)-REFERENCE
REF_LENGTHS2=(REF_SEGMENTS**2).sum(axis=1)


def world_z(obj):
    return [(obj.matrix_world @ vertex.co).z for vertex in obj.data.vertices]


def close(a,b,tol=1e-6):
    assert abs(a-b)<tol,(a,b)


def world_vertices(obj):
    return np.asarray([tuple(obj.matrix_world @ vertex.co) for vertex in obj.data.vertices])


def project_reference(points):
    """Independent nearest segment projection, returning distance and left sign."""
    output=[]
    for batch in np.array_split(np.asarray(points)[:,:2],max(1,len(points)//120)):
        relative=batch[:,None,:]-REFERENCE[None,:,:]
        fractions=np.clip((relative*REF_SEGMENTS).sum(axis=2)/REF_LENGTHS2,0,1)
        residual=relative-fractions[:,:,None]*REF_SEGMENTS
        squared=(residual**2).sum(axis=2)
        indices=squared.argmin(axis=1)
        selected=residual[np.arange(len(batch)),indices]
        segments=REF_SEGMENTS[indices]
        side=np.sign(segments[:,0]*selected[:,1]-segments[:,1]*selected[:,0])
        output.extend(np.sqrt(squared[np.arange(len(batch)),indices])*side)
    return np.asarray(output)


def crossings(points):
    """Detect proper crossings of non-adjacent closed polyline segments."""
    points=np.asarray(points)
    ends=np.roll(points,-1,axis=0)
    segments=ends-points
    found=[]
    for i in range(len(points)-2):
        indices=np.arange(i+2,len(points))
        if i==0: indices=indices[indices!=len(points)-1]
        c=points[indices]; d=ends[indices]
        def cross(a,b): return a[...,0]*b[...,1]-a[...,1]*b[...,0]
        c1=cross(segments[i],c-points[i]); c2=cross(segments[i],d-points[i])
        c3=cross(segments[indices],points[i]-c); c4=cross(segments[indices],ends[i]-c)
        hit=indices[(c1*c2 < -1e-12)&(c3*c4 < -1e-12)]
        found.extend((i,int(j)) for j in hit)
    return found


def verify_track_source():
    assert np.isfinite(REFERENCE).all()
    layers={}
    for name,offset in [('reference',0.),('inner_road',.6),('outer_road',-.6),
                        ('inner_curb',.79),('outer_curb',-.79),('inner_lane',.3),
                        ('inner_walkway_limit',1.1),('outer_walkway_limit',-1.1)]:
        hits=crossings(track.offset_points(offset))
        assert not hits,(name,hits[:8])
        layers[name]={'self_intersections':len(hits)}
    road=world_vertices(bpy.data.objects['Continuous road'])
    top=road[np.isclose(road[:,2],0.,atol=1e-6)]
    road_error=np.abs(np.abs(project_reference(top))-.6)
    assert len(top)>=2*len(REFERENCE)
    assert float(road_error.max())<.004,('Road and evaluation reference disagree',float(road_error.max()))
    paint_checks={}
    for name,offset in [('Inner white boundary',.6),('Outer white boundary',-.6)]:
        vertices=world_vertices(bpy.data.objects[name])
        distances=project_reference(vertices)
        error=np.abs(distances-offset)
        assert len(vertices)>=2*len(REFERENCE)
        assert float(error.max())<.020,(name,float(error.max()))
        paint_checks[name]={'signed_offset_m':offset,'max_distance_from_nominal_m':float(error.max()),'vertices':len(vertices)}
    dashes=[obj for obj in bpy.context.scene.objects if obj.type=='MESH' and obj.name.startswith('Centre dash')]
    assert len(dashes)>50
    dash_error=max(float(np.abs(project_reference(world_vertices(obj))).max()) for obj in dashes)
    assert dash_error<.019,('Dashed divider does not follow shared road',dash_error)
    lane=np.asarray(track.LANE_POINTS)
    lane_error=float(np.abs(project_reference(lane)-.3).max())
    assert lane_error<.004
    assert math.dist(track.LANE_POINTS[0],(0.,-3.7))<1e-6
    obstacles=[]
    for item in track.TRACK_OBSTACLES:
        root=bpy.data.objects[item['name']]
        objects=[root]+list(root.children_recursive)
        vertices=np.concatenate([world_vertices(obj) for obj in objects if obj.type=='MESH'])
        actual=[float(vertices[:,0].min()),float(vertices[:,0].max()),float(vertices[:,1].min()),float(vertices[:,1].max())]
        assert max(abs(a-b) for a,b in zip(actual,item['box']))<1e-5,(item['name'],actual,item['box'])
        assert list(root['collision_box_m'])==item['box']
        close(float(root['sensor_height_m']),item['height_m'])
        close(float(vertices[:,2].max()),item['height_m'],tol=1e-5)
        assert float(vertices[:,2].min())>=-1e-5
        assert item['height_m']>.096
        clearance=float(np.abs(project_reference(vertices)).min())-.6
        assert clearance>.1,(item['name'],clearance)
        obstacles.append({'name':item['name'],'world_box_m':actual,'height_m':item['height_m'],'minimum_vertex_clearance_to_road_m':clearance})
    # Check edge samples as well as vertices: a large plaza can cross a road
    # even when its four corners all lie outside the asphalt.
    intrusions=[]
    for obj in bpy.context.scene.objects:
        if obj.type!='MESH' or obj.name=='Continuous road': continue
        vertices=world_vertices(obj)
        if vertices[:,2].max()<=.025 or vertices[:,2].min()>=.25: continue
        samples=list(vertices)
        for edge in obj.data.edges:
            a,b=vertices[edge.vertices[0]],vertices[edge.vertices[1]]
            count=math.ceil(float(np.linalg.norm(b-a))/.08)
            if count>1: samples.extend(a+(b-a)*i/count for i in range(1,count))
        samples=np.asarray(samples)
        samples=samples[(samples[:,2]>.005)&(samples[:,2]<.25)]
        if len(samples):
            minimum=float(np.abs(project_reference(samples)).min())
            if minimum<.58: intrusions.append((obj.name,minimum))
    assert not intrusions,('Raised decoration intrudes into driving surface',intrusions)
    REPORT['track_geometry']={'source':track.metadata(),'offset_curves':layers,
        'road_edge_error_m':float(road_error.max()),'paint_boundaries':paint_checks,
        'centre_dash_objects':len(dashes),'centre_dash_max_distance_m':dash_error,
        'evaluation_lane_max_offset_error_m':lane_error,'physical_roadside_obstacles':obstacles,
        'raised_decoration_intrusions':intrusions}


def glb_positions(doc,binary):
    """Read actual exported white paint vertices, apply glTF hierarchy and axes."""
    parents={child:index for index,node in enumerate(doc['nodes']) for child in node.get('children',[])}
    worlds={}
    def transform(index):
        if index in worlds: return worlds[index]
        node=doc['nodes'][index]
        if 'matrix' in node:
            values=node['matrix']; local=Matrix([[values[r+4*c] for c in range(4)] for r in range(4)])
        else:
            rotation=node.get('rotation',[0,0,0,1])
            local=Matrix.LocRotScale(Vector(node.get('translation',[0,0,0])),Quaternion((rotation[3],*rotation[:3])),Vector(node.get('scale',[1,1,1])))
        worlds[index]=(transform(parents[index]) @ local) if index in parents else local
        return worlds[index]
    output=[]
    for index,node in enumerate(doc['nodes']):
        if 'mesh' not in node: continue
        matrix=np.asarray(transform(index))
        for primitive in doc['meshes'][node['mesh']]['primitives']:
            if doc['materials'][primitive['material']].get('name')!='line_white': continue
            accessor=doc['accessors'][primitive['attributes']['POSITION']]
            assert accessor['componentType']==5126 and accessor['type']=='VEC3'
            view=doc['bufferViews'][accessor['bufferView']]
            offset=view.get('byteOffset',0)+accessor.get('byteOffset',0)
            positions=np.ndarray((accessor['count'],3),dtype='<f4',buffer=binary,offset=offset,strides=(view.get('byteStride',12),4)).copy()
            positions=np.c_[positions,np.ones(len(positions))] @ matrix.T
            output.extend(positions[:,[0,2,1]]*np.asarray([1,-1,1]))
    return np.asarray(output)


def verify_track_export(doc,binary):
    paint=glb_positions(doc,binary)
    paint=paint[np.isclose(paint[:,2],.0012,atol=1e-5)]
    assert len(paint)>4*len(REFERENCE)
    coverage={}
    for name,offset in [('inner',.6),('outer',-.6)]:
        expected=np.asarray(track.offset_points(offset))
        # A KD tree checks coverage in the actual combined GLB, rather than
        # trusting the source names that batching deliberately removes.
        from mathutils.kdtree import KDTree
        tree=KDTree(len(paint))
        for index,point in enumerate(paint): tree.insert((float(point[0]),float(point[1]),0.),index)
        tree.balance()
        maximum=max(tree.find((float(p[0]),float(p[1]),0.))[2] for p in expected)
        assert maximum<.026,('Missing road marking in exported GLB',name,maximum)
        coverage[name]={'max_distance_to_exported_paint_m':maximum,'reference_samples':len(expected)}
    primitives=sum(len(mesh['primitives']) for mesh in doc['meshes'])
    assert primitives<=40,('Static mesh batching regression',primitives)
    REPORT['track_geometry']['exported_boundary_coverage']=coverage
    REPORT['track_geometry']['static_primitive_count']=primitives


for name,items in {
    'track':{'Architectural terrain slab':-.060,'Green campus ground':-.030,
             'Continuous road':0.0,'Outer perimeter path':.035,'Outer stone curb':.060},
    'parking':{'Parking terrain slab':-.060,'Parking campus ground':-.030,
               'Parking paved apron':0.0,'North walkway':.035,'Goal bay inset':.0006},
}.items():
    bpy.ops.wm.open_mainfile(filepath=str(ROOT/'assets-source'/f'{name}.blend'))
    heights={}
    for node,expected in items.items():
        obj=bpy.data.objects[node]
        heights[node]=round(max(world_z(obj)),6)
        close(heights[node],expected)
    paints=[o for o in bpy.context.scene.objects if o.type=='MESH' and
            (o.name.startswith(('Inner white boundary','Outer white boundary','Centre dash','Start checker'))
             if name=='track' else o.name.startswith(('Goal bay side','Goal bay back','Neighbour bay marking','Neighbour bay back','Apron boundary')))]
    for obj in paints:
        zs=world_z(obj)
        close(min(zs),.0012)
        close(max(zs),.0012)
        assert all(p.normal.z>.999 for p in obj.data.polygons),obj.name
    assert not any(o.name.startswith('TeachingCar') for o in bpy.context.scene.objects)
    REPORT['sources'][name]={'top_heights_m':heights,'single_face_paint_objects':len(paints)}
    if name=='track': verify_track_source()

bpy.ops.wm.open_mainfile(filepath=str(ROOT/'assets-source'/'car.blend'))
expected_nodes={
    'steer_fl':(.26,.096,.045),'steer_fr':(.26,-.096,.045),
    'wheel_rl':(0,.096,.045),'wheel_rr':(0,-.096,.045),
    'camera_optical_front':(.335,0,.18),'camera_optical_rear':(-.085,0,.18),
    'ultrasonic_front':(.33,0,.096),'ultrasonic_rear':(-.07,0,.096),
    'ultrasonic_left':(.13,.11,.096),'ultrasonic_right':(.13,-.11,.096),
}
for name,expected in expected_nodes.items():
    actual=bpy.data.objects[name].matrix_world.translation
    for a,b in zip(actual,expected):
        close(a,b)
for name in ['wheel_fl','wheel_fr','wheel_rl','wheel_rr']:
    root=bpy.data.objects[name]
    heights=[z for child in root.children_recursive if child.type=='MESH' for z in world_z(child)]
    close(min(heights),0.0,tol=1e-5)
assert not any(o.name.startswith('Temporary sensor socket') for o in bpy.context.scene.objects)
REPORT['sources']['car']={'validated_mount_nodes':list(expected_nodes),'wheel_contact_height_m':0.0,'temporary_cutters_exported':False}

for name in ['track','parking','car']:
    file=ROOT/'frontend'/'public'/'assets'/f'{name}.glb'
    data=file.read_bytes()
    magic,version,length=struct.unpack_from('<4sII',data)
    assert magic==b'glTF' and version==2 and length==len(data)
    n,kind=struct.unpack_from('<II',data,12)
    doc=json.loads(data[20:20+n])
    binary_length,binary_kind=struct.unpack_from('<I4s',data,20+n)
    assert binary_kind==bytes([66,73,78,0])
    binary=data[28+n:28+n+binary_length]
    assert not doc.get('cameras')
    assert not doc.get('extensions',{}).get('KHR_lights_punctual')
    assert all(m.get('alphaMode','OPAQUE')=='OPAQUE' for m in doc.get('materials',[]))
    assert all(not m.get('doubleSided',False) for m in doc.get('materials',[]))
    nodes={o.get('name') for o in doc['nodes']}
    if name=='car':
        assert set(expected_nodes).issubset(nodes)
        assert {'TeachingCar','wheel_fl','wheel_fr','camera_front','camera_rear','camera_led_front','camera_led_rear'}.issubset(nodes)
    else:
        assert 'TeachingCar' not in nodes
    if name=='track': verify_track_export(doc,binary)
    REPORT['exports'][name]={'bytes':len(data),'meshes':len(doc['meshes']),
       'materials':len(doc.get('materials',[])),'all_opaque':True,'backface_culling':True,
       'triangles':sum(doc['accessors'][p['indices']]['count']//3 for m in doc['meshes'] for p in m['primitives'])}

metadata=json.loads((ROOT/'frontend'/'public'/'assets'/'asset-metadata.json').read_text(encoding='utf-8'))
assert metadata['track']['geometry_sha256']==track.metadata()['geometry_sha256']
assert metadata['track']['roadside_obstacles']==track.TRACK_OBSTACLES
for filename,size in metadata['files'].items():
    assert (ROOT/'frontend'/'public'/'assets'/filename).stat().st_size==size,(filename,size)

(ROOT/'assets-source'/'audit_geometry_report.json').write_text(json.dumps(REPORT,ensure_ascii=False,indent=2),encoding='utf-8')
print('GEOMETRY_AUDIT_PASSED '+json.dumps(REPORT,ensure_ascii=False))
