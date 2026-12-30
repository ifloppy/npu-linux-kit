# SPDX-License-Identifier: AGPL-3.0-or-later
"""Mild, local iris redirection. Does not synthesize hidden eyes."""
import time
from pathlib import Path
import cv2
import numpy as np


class Gaze:
    def __init__(self):
        import mediapipe as mp
        self.mp = mp
        vision = mp.tasks.vision
        opts = vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(Path(".local/face.task").resolve())),
            running_mode=vision.RunningMode.VIDEO, num_faces=1)
        self.model = vision.FaceLandmarker.create_from_options(opts)
        self.stamp = -1
        self.delta = None
        self.active = False

    def close(self):
        self.model.close()

    def apply(self, frame, strength):
        self.active = False
        h,w = frame.shape[:2]
        rgb = cv2.cvtColor(cv2.resize(frame, (640,round(h*640/w))),cv2.COLOR_BGR2RGB)
        self.stamp = max(self.stamp+1, time.monotonic_ns()//1000000)
        data = self.model.detect_for_video(
            self.mp.Image(image_format=self.mp.ImageFormat.SRGB,data=rgb),self.stamp)
        if not data.face_landmarks:
            self.delta = None
            return frame
        points = np.array([(p.x*w,p.y*h) for p in data.face_landmarks[0]],np.float32)
        return self.correct(frame,points,strength)

    def correct(self, frame, p, strength):
        eyes = []
        for left,right,top,bottom,iris in [(33,133,159,145,468),(362,263,386,374,473)]:
            axis = p[right]-p[left]
            width = np.linalg.norm(axis)
            if width < 15:
                self.delta = None
                return frame
            u = axis/width
            v = np.array([-u[1],u[0]])
            height = np.dot(p[bottom]-p[top],v)
            if height < .14*width or abs(u[1])>.55:
                self.delta = None
                return frame
            middle = (p[top]+p[bottom])*.5
            center = (p[left]+p[right])*.5
            target = center + v*(np.dot(middle-center,v)-.06*height)
            shift = target-p[iris]
            delta = np.array([shift@u,shift@v])/width
            if abs(delta[0])>.24 or abs(delta[1])>.18:
                self.delta = None
                return frame
            eyes.append((middle,u,v,width,height,delta))
        if min(e[3] for e in eyes) < .68*max(e[3] for e in eyes):
            self.delta = None
            return frame
        # A shared correction preserves binocular convergence.
        d = np.clip((eyes[0][-1]+eyes[1][-1])*.5,[-.11,-.085],[.11,.085])
        self.delta = d if self.delta is None else .55*d+.45*self.delta
        result = frame.copy()
        for middle,u,v,width,height,_ in eyes:
            x,y = np.rint(middle).astype(int)
            r = int(.72*width)+3
            if x<r or y<r or x+r>=frame.shape[1] or y+r>=frame.shape[0]:
                continue
            roi = frame[y-r:y+r,x-r:x+r]
            yy,xx = np.indices(roi.shape[:2],dtype=np.float32)
            dx,dy = xx-r+x-middle[0], yy-r+y-middle[1]
            dist = ((dx*u[0]+dy*u[1])/(width*.49))**2 + ((dx*v[0]+dy*v[1])/(height*.63))**2
            weight = np.clip((1-dist)*1.5,0,1)
            weight = weight*weight*(3-2*weight)
            move = (u*self.delta[0]+v*self.delta[1])*width*(strength/100)
            result[y-r:y+r,x-r:x+r] = cv2.remap(roi, (xx-move[0]*weight).astype('f'),
                (yy-move[1]*weight).astype('f'), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
            self.active = True
        return result
