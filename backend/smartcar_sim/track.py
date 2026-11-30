"""Shared metre-scale geometry for Blender and simulator evaluation.

This module deliberately uses only Python's standard library. Blender loads it
directly by file path, without importing the runtime package. Its route is used
to create visible road geometry and evaluate student driving, never to steer.
Positive offsets follow the left normal of the counter-clockwise reference.
"""
from bisect import bisect_right
import hashlib
import json
import math

ROAD_WIDTH = 1.2
LANE_WIDTH = .6
LANE_OFFSET = .3
SAMPLE_SPACING = .025
TRACK_ID = 'campus-complex-v1.3'
START_REAR_AXLE = (0., -3.7, 0.)


def _reference_source():
    points = []

    def line(a, b, deformation=None):
        count = max(2, math.ceil(math.dist(a, b) / .005))
        for i in range(count):
            t = i / count
            x, y = a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1])
            points.append(deformation(x, y) if deformation else (x, y))

    def arc(center, angle):
        count = 630
        for i in range(count):
            theta = angle + math.pi*.5*i/count
            points.append((center[0]+2*math.cos(theta), center[1]+2*math.sin(theta)))

    # Keep an honest launch straight; vary curvature on the other three sides.
    # Sin-squared bumps have zero slope at each join, preserving tangent
    # continuity. The inner and outer offsets remain regular (|k|*.6 < 1).
    line((0., -4.), (4., -4.))
    arc((4., -2.), -math.pi/2)
    line((6., -2.), (6., 2.),
         lambda x, y: (x-.65*math.sin(math.pi*(y+2)/4)**2, y))
    arc((4., 2.), 0.)
    line((4., 4.), (-4., 4.),
         lambda x, y: (x, y-1.65*math.sin(math.pi*(x+4)/8)**2))
    arc((-4., 2.), math.pi/2)
    line((-6., 2.), (-6., -2.),
         lambda x, y: (x+.65*math.sin(math.pi*(y+2)/4)**2, y))
    arc((-4., -2.), math.pi)
    line((-4., -4.), (0., -4.))
    return points


def _resample(points):
    closed = points + [points[0]]
    stations = [0.]
    for a, b in zip(closed, closed[1:]):
        stations.append(stations[-1]+math.dist(a, b))
    length = stations[-1]
    count = math.ceil(length/SAMPLE_SPACING)
    result = []
    for i in range(count):
        station = i*length/count
        j = min(len(points)-1, bisect_right(stations, station)-1)
        fraction = (station-stations[j])/(stations[j+1]-stations[j])
        a, b = closed[j], closed[j+1]
        result.append((a[0]+fraction*(b[0]-a[0]), a[1]+fraction*(b[1]-a[1])))
    return result


REFERENCE_POINTS = _resample(_reference_source())
_COUNT = len(REFERENCE_POINTS)
_TANGENTS = []
for i in range(_COUNT):
    a, b = REFERENCE_POINTS[(i-1) % _COUNT], REFERENCE_POINTS[(i+1) % _COUNT]
    dx, dy = b[0]-a[0], b[1]-a[1]
    norm = math.hypot(dx, dy)
    _TANGENTS.append((dx/norm, dy/norm))
_STATIONS = [0.]
for i, a in enumerate(REFERENCE_POINTS):
    _STATIONS.append(_STATIONS[-1]+math.dist(a, REFERENCE_POINTS[(i+1) % _COUNT]))
REFERENCE_LENGTH = _STATIONS[-1]


def offset_points(offset=0.):
    """Return one point per reference vertex, offset along its left normal."""
    return [(x-ty*offset, y+tx*offset)
            for (x, y), (tx, ty) in zip(REFERENCE_POINTS, _TANGENTS)]


LANE_POINTS = offset_points(LANE_OFFSET)


def sample_reference(s, offset=0.):
    """Sample arc length on the reference and return x, y, heading (radians)."""
    station = float(s) % REFERENCE_LENGTH
    i = min(_COUNT-1, bisect_right(_STATIONS, station)-1)
    j = (i+1) % _COUNT
    t = (station-_STATIONS[i])/(_STATIONS[i+1]-_STATIONS[i])
    a, b = REFERENCE_POINTS[i], REFERENCE_POINTS[j]
    ta, tb = _TANGENTS[i], _TANGENTS[j]
    tx, ty = ta[0]+t*(tb[0]-ta[0]), ta[1]+t*(tb[1]-ta[1])
    norm = math.hypot(tx, ty)
    tx, ty = tx/norm, ty/norm
    return (a[0]+t*(b[0]-a[0])-ty*offset,
            a[1]+t*(b[1]-a[1])+tx*offset, math.atan2(ty, tx))


def _roadside_objects():
    # These explicit small axis-aligned solids are rendered from exactly these
    # boxes; collision and sonar use their ground footprint. No invisible walls
    # run along the lane, and the initial straight driving experiment stays open.
    result = []
    for index, fraction in enumerate((.22, .31, .43, .55, .67, .77)):
        x, y, _ = sample_reference(REFERENCE_LENGTH*fraction, -1.05)
        half = .07
        cone = index in (0, 5)
        result.append({'name': f'Roadside safety {"cone" if cone else "bollard"} {index+1:02}',
                       'type': 'cone' if cone else 'bollard',
                       'box': [x-half, x+half, y-half, y+half],
                       'height_m': .22 if cone else .24})
    return result


TRACK_OBSTACLES = _roadside_objects()


def metadata():
    """Serializable source-of-truth identity and dimensions for asset auditing."""
    digest = hashlib.sha256(json.dumps(REFERENCE_POINTS, separators=(',', ':')).encode()).hexdigest()
    return {'id': TRACK_ID, 'reference_shape': 'closed_s_curve_campus_circuit',
            'reference_half_extents': [6., 4.], 'road_width': ROAD_WIDTH,
            'lane_width': LANE_WIDTH, 'inner_lane_offset': -LANE_OFFSET,
            'left_normal_lane_offset': LANE_OFFSET, 'start_rear_axle': list(START_REAR_AXLE),
            'reference_length_m': REFERENCE_LENGTH, 'sample_count': _COUNT,
            'geometry_sha256': digest, 'roadside_obstacles': TRACK_OBSTACLES,
            'features': ['launch_straight', 'east_s_bend', 'north_compound_bend', 'west_s_bend']}
