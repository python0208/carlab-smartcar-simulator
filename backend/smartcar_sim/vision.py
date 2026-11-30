"""Pixel-only lane perception. Uses camera calibration and nominal lane width, never map/pose."""
from dataclasses import dataclass
import math
import cv2
import numpy as np

LEFT = (0, 210, 255)
RIGHT = (235, 110, 220)
CENTER = (100, 235, 100)
INFERRED = (40, 170, 240)

@dataclass
class Perception:
    speed: float
    steering: float
    stages: dict
    metrics: dict

class LaneTracker:
    def __init__(self, lane_width=.60, wheelbase=.26):
        self.lane_width=lane_width
        self.wheelbase=wheelbase
        self.last_steering=0.
        self.missing=0

    @staticmethod
    def fit(points):
        if len(points)<3: return None
        p=np.asarray(points,dtype=float)
        if np.ptp(p[:,0])<.05: return None
        degree=2 if len(points)>=6 and np.ptp(p[:,0])>.18 else 1
        curve=np.polyfit(p[:,0],p[:,1],degree)
        error=np.abs(np.polyval(curve,p[:,0])-p[:,1])
        inliers=p[error<.06]
        if len(inliers)<3: return None
        curve=np.polyfit(inliers[:,0],inliers[:,1],degree if len(inliers)>=degree+2 else 1)
        return {'curve':curve,'points':inliers,'support':len(inliers),'span':float(np.ptp(inliers[:,0]))}

    @staticmethod
    def center_from_boundary(boundary, side, width):
        p=boundary['points']
        x=np.linspace(max(.48,float(p[:,0].min())),min(1.65,float(p[:,0].max())),24)
        curve=boundary['curve']; y=np.polyval(curve,x)
        slope=np.polyval(np.polyder(curve),x); norm=np.sqrt(1+slope*slope)
        return np.column_stack((x+side*width/2*slope/norm,y-side*width/2/norm))

    def process(self, image, config=None):
        config=config or {}
        h,w=image.shape[:2]
        fov=float(config.get('fov',100)); height=float(config.get('height_m',.18))
        pitch=math.radians(float(config.get('pitch',18))); mount=.335
        focal=w/(2*math.tan(math.radians(fov/2)))
        sine,cosine=math.sin(pitch),math.cos(pitch)
        hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
        binary=cv2.inRange(hsv,np.array([0,0,170]),np.array([180,75,255]))
        roi=binary.copy(); roi[:int(h*.36)]=0; roi[int(h*.78):]=0
        candidate_view=image.copy()
        left_points=[]; right_points=[]
        projected_pixels=[]
        curvature=math.tan(self.last_steering)/self.wheelbase
        for row in range(int(h*.38),int(h*.75),max(1,h//100)):
            q=(row-h/2)/focal; denominator=sine+q*cosine
            if denominator<.10: continue
            ground_x=mount+height*(cosine-q*sine)/denominator
            if not .47<ground_x<1.85: continue
            scale=height/(focal*denominator)
            xs=np.flatnonzero(roi[row])
            groups=np.split(xs,np.flatnonzero(np.diff(xs)>2)+1) if len(xs) else []
            candidates=[]
            for group in groups:
                if len(group)<2: continue
                thickness=len(group)*scale
                if not .006<thickness<.095: continue
                pixel=float(group.mean()); lateral=(w/2-pixel)*scale
                if abs(lateral)>1.6: continue
                candidates.append((lateral,pixel))
            predicted=.5*curvature*ground_x*ground_x
            normal_width=self.lane_width/2*math.sqrt(1+(curvature*ground_x)**2)
            used=set()
            for side,points,color in [(1,left_points,LEFT),(-1,right_points,RIGHT)]:
                expected=predicted+side*normal_width
                ranked=sorted(enumerate(candidates),key=lambda it:abs(it[1][0]-expected))
                for index,(lateral,pixel) in ranked:
                    if index in used or abs(lateral-expected)>.27: continue
                    # A candidate must lie on its side of the expected lane center.
                    if side*(lateral-predicted)<.08: continue
                    points.append((ground_x,lateral)); used.add(index)
                    projected_pixels.append((int(pixel),row,side))
                    cv2.circle(candidate_view,(int(pixel),row),2,color,-1)
                    break
        left=self.fit(left_points); right=self.fit(right_points)
        center_sets=[]
        if left: center_sets.append(self.center_from_boundary(left,1,self.lane_width))
        if right: center_sets.append(self.center_from_boundary(right,-1,self.lane_width))
        # Reject a mismatched second edge rather than pretending the detected lane is valid.
        if left and right:
            x=.85
            l=float(np.polyval(left['curve'],x)); r=float(np.polyval(right['curve'],x))
            slope=(float(np.polyval(np.polyder(left['curve']),x))+float(np.polyval(np.polyder(right['curve']),x)))/2
            measured_width=(l-r)/math.sqrt(1+slope*slope)
            if not .40<measured_width<.82:
                weaker=right if left['support']>=right['support'] else left
                if weaker is right: right=None; center_sets=[self.center_from_boundary(left,1,self.lane_width)]
                else: left=None; center_sets=[self.center_from_boundary(right,-1,self.lane_width)]
        center_curve=None; lookahead=None
        if center_sets:
            # Each boundary contributes equally, so long solid stripes do not erase measured dashes.
            centers=np.concatenate(center_sets)
            center_curve=np.polyfit(centers[:,0],centers[:,1],2 if len(centers)>5 else 1)
            x=float(np.clip(.85,centers[:,0].min(),centers[:,0].max()))
            y=float(np.polyval(center_curve,x)); lookahead=(x,y)
            target=math.atan(2*self.wheelbase*y/(x*x+y*y))
            self.last_steering=.35*self.last_steering+.65*float(np.clip(target,-.50,.50))
            self.missing=0
            speed=max(.20,.48-abs(self.last_steering)*.60)
            if not (left and right): speed=min(speed,.38)
        else:
            self.missing+=1
            speed=.08 if self.missing<=3 else 0.
        left_status='detected' if left else ('inferred_from_right' if right else 'lost')
        right_status='detected' if right else ('inferred_from_left' if left else 'lost')
        support_left=left['support'] if left else 0
        support_right=right['support'] if right else 0
        confidence=min(1.,.25+(.30 if left else 0)+(.30 if right else 0)+min(support_left+support_right,30)*.005) if center_sets else 0.
        if self.missing: confidence=0.
        fits=image.copy(); middle=image.copy(); overlay=image.copy()
        def project(x,y):
            forward=x-mount
            depth=forward*cosine+height*sine
            if depth<=.02: return None
            u=w/2-focal*y/depth
            v=h/2+focal*(height*cosine-forward*sine)/depth
            if not (-w<u<2*w and -h<v<2*h): return None
            return int(u),int(v)
        def draw_curve(destination,curve,color,dashed=False):
            if curve is None: return
            last=None
            for i,x in enumerate(np.linspace(.48,1.8,75)):
                point=project(x,float(np.polyval(curve,x)))
                if point and last and (not dashed or (i//4)%2==0): cv2.line(destination,last,point,color,2,cv2.LINE_AA)
                last=point
        left_curve=left['curve'] if left else None; right_curve=right['curve'] if right else None
        if center_curve is not None:
            # Inferred edges are intentionally drawn as dashed orange, never as measured fits.
            if left_curve is None: left_curve=center_curve.copy(); left_curve[-1]+=self.lane_width/2
            if right_curve is None: right_curve=center_curve.copy(); right_curve[-1]-=self.lane_width/2
        for destination in (fits,overlay):
            draw_curve(destination,left_curve,LEFT if left else INFERRED,not bool(left))
            draw_curve(destination,right_curve,RIGHT if right else INFERRED,not bool(right))
        for destination in (middle,overlay):
            draw_curve(destination,center_curve,CENTER)
            if lookahead:
                point=project(*lookahead)
                if point: cv2.circle(destination,point,5,CENTER,-1)
        cv2.putText(candidate_view,f'L pixels {support_left} | R pixels {support_right}',(7,17),cv2.FONT_HERSHEY_SIMPLEX,.40,(0,180,255),1)
        cv2.putText(fits,f'L {"measured" if left else "inferred" if right else "lost"} | R {"measured" if right else "inferred" if left else "lost"}',(7,17),cv2.FONT_HERSHEY_SIMPLEX,.40,(0,180,255),1)
        cv2.putText(middle,'Green: estimated lane center',(7,17),cv2.FONT_HERSHEY_SIMPLEX,.40,CENTER,1)
        cv2.putText(overlay,f'v {speed:.2f} m/s | steer {math.degrees(self.last_steering):+.1f} deg',(7,17),cv2.FONT_HERSHEY_SIMPLEX,.40,(0,180,255),1)
        cv2.putText(overlay,f'confidence {confidence:.0%} | lost {self.missing}',(7,34),cv2.FONT_HERSHEY_SIMPLEX,.40,(0,180,255),1)
        metrics={'left_support':support_left,'right_support':support_right,'left_status':left_status,'right_status':right_status,
                 'confidence':round(confidence,3),'speed_mps':round(speed,4),'steering_rad':round(self.last_steering,5),
                 'missing_frames':self.missing,'center_source':'two_measured_edges' if left and right else 'one_edge_plus_width' if center_sets else 'unavailable',
                 'lookahead_m':list(lookahead) if lookahead else None}
        stages={'1 二值化与 ROI':roi,'2 车道线像素':candidate_view,'3 边界检测拟合':fits,'4 车道中心线':middle,'5 控制结果叠加':overlay}
        return Perception(speed,self.last_steering,stages,metrics)
