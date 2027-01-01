# SPDX-License-Identifier: GPL-3.0-or-later
"""Art-directed parts on a true XYZ grid. No sprites, imported meshes or textures."""
import math
from collections import defaultdict

BASE={
 'line':'382941','black':'28233e','skin':'ffdec3','rose':'f4aa99','chin':'ec998c','flush':'f39093','lip':'9c4b5b',
 'paper':'fff9ef','pearl':'fff1e5','silver':'bdc3e0','cream':'fff3cf','gold':'ffca59','brass':'b66c3c',
 'star':'fff9ac','leaf':'68bebc','jet':'241b3b','snow':'ffffff','aqua':'82f6f3',
 'h0':'885373','h1':'bf7b99','h2':'eaabc0','h3':'ffcfda','h4':'fff1e6',
 'c0':'3c253e','c1':'70394d','c2':'ad3842','c3':'f4685d',
 'a0':'3e3353','a1':'644757','a2':'b4706a','a3':'edaaa6',
 'eye0':'521569','eye1':'b458c1','eye2':'48d8fe'}

def triplet(code):
    return tuple(int(code[i:i+2],16) for i in (0,2,4))

def tint(a,b,t):
    return ''.join('%02x'%max(0,min(255,round(x*(1-t)+y*t)))for x,y in zip(triplet(a),triplet(b)))

def colours(hair,cloth,accent,eye):
    p=BASE.copy()
    p.update(h0=tint(hair,'38274e',.68),h1=tint(hair,'543575',.35),h2=tint(hair,'79496a',.123),h3=hair,h4=tint(hair,'fffcea',.77))
    for name,v in [('c',cloth),('a',accent)]:
        p.update({name+'0':tint(v,'231945',.7),name+'1':tint(v,'3d2850',.39),name+'2':v,name+'3':tint(v,'fff2df',.42)})
    p.update(eye0=tint(eye,'130f38',.56),eye1=eye,eye2=tint(eye,'90ffff',.68))
    return p

PIVOTS={'body':(0,0,10),'head':(0,0,21),'armL':(-6,0,18),'armR':(6,0,18),'footL':(-3,0,9),'footR':(3,0,9),'trail':(0,4,17)}
LABELS={'body':'身体','head':'头部','armL':'左侧手臂','armR':'右侧手臂','footL':'左侧鞋袜','footR':'右侧鞋袜','trail':'背饰'}

class Clay:
    def __init__(self):
        self.parts={k:{} for k in PIVOTS}
        self.choose('body')
    def choose(self,k):
        self.p=self.parts[k]
    def v(self,x,y,z,c):
        self.p[int(round(x)),int(round(y)),int(round(z))]=c
    def box(self,x1,x2,y1,y2,z1,z2,c):
        for x in range(min(x1,x2),max(x1,x2)+1):
            for y in range(min(y1,y2),max(y1,y2)+1):
                for z in range(min(z1,z2),max(z1,z2)+1):
                    self.p[x,y,z]=c
    def oval(self,cx,cy,z,rx,ry,c,power=2.2):
        rx=max(rx,.51);ry=max(ry,.51)
        for x in range(math.ceil(cx-rx),math.floor(cx+rx)+1):
            step=ry*(max(0.,1.-(abs(x-cx)/rx)**power))**(1./power)
            for y in range(math.ceil(cy-step),math.floor(cy+step)+1):
                self.p[x,y,z]=c
    def orb(self,x,y,z,rx,ry,rz,c,power=2.2):
        for t in range(math.ceil(z-rz),math.floor(z+rz)+1):
            a=max(0,1.-(abs(t-z)/rz)**power)**(1./power)
            self.oval(x,y,t,rx*a,ry*a,c,power)
    def path(self,coords,c,r=0.):
        # A tapered 3D stroke. Optional additional components are radii.
        def entry(q):
            extra=list(q[3:]) or [r]
            return tuple(q[:3])+tuple((extra+[extra[-1]]*2)[:3])
        pts=[entry(q) for q in coords]
        prev=None
        for a,b in zip(pts,pts[1:]):
            steps=max(1,2*int(math.ceil(max(abs(x-y)for x,y in zip(a,b)))))
            for j in range(steps+1):
                x,y,z,rx,ry,rz=(l+(u-l)*j/steps for l,u in zip(a,b))
                x,y,z=map(round,(x,y,z))
                if prev and max(rx,ry,rz)<1.39:
                    link=list(prev)
                    for k,dst in enumerate((x,y,z)):
                        if dst!=link[k]:
                            link[k]=dst
                            self.p.setdefault(tuple(link),c)
                prev=(x,y,z)
                if max(rx,ry,rz)<.8:self.v(x,y,z,c)
                else:self.orb(x,y,z,rx,ry,max(.52,rz),c)
    def stamp(self,x,y,z,rows,col,mirror=1):
        for dy,row in enumerate(rows):
            for dx,key in enumerate(row):
                if key in col:self.v(x+dx*mirror,y,z-dy,col[key])
    def flower(self,x,y,z,r=1,metal=True):
        for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)):
            self.v(x+dx*r,y,z+dz*r,'gold'if metal else'paper')
            if r==2:
                self.v(x+dx,y,z+dz,'star')
        self.v(x,y,z,'star'if metal else'gold')
