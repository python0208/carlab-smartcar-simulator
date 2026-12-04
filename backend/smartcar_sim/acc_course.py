"""Planar racing line projection and road validation shared by ACC scoring and examples."""

import numpy as np

from . import acc_track
from .course import RoadSurface

_POINTS=np.asarray(acc_track.LANE_POINTS)
_EDGES=np.roll(_POINTS,-1,axis=0)-_POINTS
_LENGTHS=np.linalg.norm(_EDGES,axis=1)
_LENGTHS_SQUARED=_LENGTHS**2
_STATIONS=np.asarray(acc_track.LANE_STATIONS[:-1])
SURFACE=RoadSurface(acc_track.offset_points(-acc_track.HALF_WIDTH),
                    acc_track.offset_points(acc_track.HALF_WIDTH))


def lane_position(x,y):
    """Return station and signed lateral error relative to the driving lane."""
    delta=np.array((x,y))-_POINTS
    fractions=np.clip((delta*_EDGES).sum(axis=1)/_LENGTHS_SQUARED,0.,1.)
    residual=delta-fractions[:,None]*_EDGES
    i=int((residual**2).sum(axis=1).argmin())
    cross=_EDGES[i,0]*residual[i,1]-_EDGES[i,1]*residual[i,0]
    return float(_STATIONS[i]+fractions[i]*_LENGTHS[i]),float(np.copysign(np.linalg.norm(residual[i]),cross))


def station_delta(previous,current):
    length=acc_track.LANE_LENGTH
    return (current-previous+length/2)%length-length/2
