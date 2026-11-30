"""Perception tests synthesize camera pixels from ground stripes; no simulator route is used."""
import math
import cv2
import numpy as np
import pytest
from smartcar_sim.vision import LaneTracker

CONFIG={'fov':100,'height_m':.18,'pitch':18}

def lane_image(curvature=0.,left=True,right=True,dashed=True):
    image=np.full((240,320,3),(88,94,94),np.uint8)
    focal=320/(2*math.tan(math.radians(50))); pitch=math.radians(18)
    def point(x,y):
        forward=x-.335; depth=forward*math.cos(pitch)+.18*math.sin(pitch)
        return (int(160-focal*y/depth),int(120+focal*(.18*math.cos(pitch)-forward*math.sin(pitch))/depth))
    for side,enabled in [(1,left),(-1,right)]:
        if not enabled: continue
        for start in np.arange(.48,2.40,.006):
            if side<0 and dashed and (start%.48)>.24: continue
            y=curvature*start*start/2+side*.3*math.sqrt(1+(curvature*start)**2)
            cv2.circle(image,point(start,y),1,(245,245,245),-1)
    return image

def test_both_solid_and_dashed_edges_are_real_detections():
    result=LaneTracker().process(lane_image(),CONFIG)
    assert result.metrics['left_support']>=3
    assert result.metrics['right_support']>=3
    assert result.metrics['left_status']=='detected'
    assert result.metrics['right_status']=='detected'
    assert result.metrics['center_source']=='two_measured_edges'
    assert abs(result.steering)<.05
    assert len(result.stages)==5

def test_missing_dash_is_marked_inferred_not_detected():
    result=LaneTracker().process(lane_image(right=False),CONFIG)
    assert result.metrics['left_status']=='detected'
    assert result.metrics['right_status']=='inferred_from_left'
    assert result.metrics['right_support']==0
    assert result.metrics['center_source']=='one_edge_plus_width'

@pytest.mark.parametrize('curvature',[-.35,.35])
def test_changing_pixels_changes_control_direction(curvature):
    result=LaneTracker().process(lane_image(curvature),CONFIG)
    assert result.steering*curvature>0
    assert abs(result.steering)>.025

def test_blank_camera_stops_vehicle_and_reports_loss():
    tracker=LaneTracker()
    tracker.process(lane_image(),CONFIG)
    for _ in range(10): result=tracker.process(np.zeros((240,320,3),np.uint8),CONFIG)
    assert result.speed==0
    assert result.metrics['left_status']=='lost'
    assert result.metrics['right_status']=='lost'
    assert result.metrics['confidence']==0
    assert result.metrics['center_source']=='unavailable'
