"""Shared metre-scale geometry for the Riverside racing circuit (stdlib only)."""

from bisect import bisect_right
import math

HALF_WIDTH = .72
LANE_OFFSET = .36
LEAD_START_M = 1.90
_SPACING = .025


def _circuit():
    points=[]

    def straight(start,end):
        steps=math.ceil(math.dist(start,end)/_SPACING)
        for i in range(steps):
            t=i/steps
            points.append((start[0]+t*(end[0]-start[0]),start[1]+t*(end[1]-start[1])))

    def hairpin(x,y,r,start):
        steps=math.ceil(math.pi*r/_SPACING)
        for i in range(steps):
            theta=start+math.pi*i/steps
            points.append((x+r*math.cos(theta),y+r*math.sin(theta)))

    # Timing line, pit straight, tight east hairpin, riverside S, sweeping west turn.
    straight((-3.4,-3.3),(4.7,-3.3))
    hairpin(4.7,-1.2,2.1,-math.pi/2)
    for i in range(420):
        t=i/420
        eased=t**3*(10+t*(-15+6*t))
        points.append((4.7-9.6*t,.9+2.5*eased))
    hairpin(-4.9,.05,3.35,math.pi/2)
    straight((-4.9,-3.3),(-3.4,-3.3))
    return tuple(points)


CENTER_POINTS = _circuit()


def _tangents(points):
    result=[]
    for i in range(len(points)):
        a,b=points[i-1],points[(i+1)%len(points)]
        distance=math.dist(a,b)
        result.append(((b[0]-a[0])/distance,(b[1]-a[1])/distance))
    return tuple(result)


CENTER_TANGENTS = _tangents(CENTER_POINTS)


def offset_points(offset=0.):
    return tuple((x-ty*offset,y+tx*offset) for (x,y),(tx,ty) in zip(CENTER_POINTS,CENTER_TANGENTS))


def _stations(points):
    stations=[0.]
    for a,b in zip(points,points[1:]+points[:1]):
        stations.append(stations[-1]+math.dist(a,b))
    return tuple(stations)


CENTER_STATIONS = _stations(CENTER_POINTS)
CENTER_LENGTH = CENTER_STATIONS[-1]
LANE_POINTS = offset_points(LANE_OFFSET)
LANE_STATIONS = _stations(LANE_POINTS)
LANE_LENGTH = LANE_STATIONS[-1]


def _sample(s, points, stations, offset=0.):
    station=s%stations[-1]
    i=bisect_right(stations,station)-1
    j=(i+1)%len(points)
    f=(station-stations[i])/(stations[i+1]-stations[i])
    (x,y),(xx,yy)=points[i],points[j]
    (tx,ty),(ux,uy)=CENTER_TANGENTS[i],CENTER_TANGENTS[j]
    heading=math.atan2(ty+(uy-ty)*f,tx+(ux-tx)*f)
    return x+(xx-x)*f-math.sin(heading)*offset,y+(yy-y)*f+math.cos(heading)*offset,heading


def sample_center(s, offset=0.):
    return _sample(s,CENTER_POINTS,CENTER_STATIONS,offset)


def sample_lane(s):
    return _sample(s,LANE_POINTS,LANE_STATIONS)
