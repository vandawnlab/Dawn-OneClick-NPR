# SPDX-License-Identifier: GPL-3.0-or-later
"""Micropixel expressions anchored in the rotating head's local grid."""
import math
import numpy as np

def feature(cut,port,angle,mood):
    h,a,b,r,p0,p1,p2,p3,p4,p5=port
    yaw=math.remainder(angle,360.)
    sign=-1 if yaw<0 else 1
    t=abs(yaw)
    if t<3 or t>87:return None
    pupil=math.radians(t)
    size=2 if cut=='DETAIL' else 1 if cut=='PUFF' else 0
    c=math.cos(pupil);sn=math.sin(pupil)
    offset=sn*r
    near=math.floor(offset-c*(a if sign==1 else b)+.5)
    gap0=(a+b)*c
    top=(5,6,7)[size]
    far=min(top,max(near+3,near+math.floor(gap0+.5)))
    two=t<(58 if size!=2 else 61) and far-near>=3
    if not two:far=near
    # The front tooth of the fringe stays in the part's own palette.
    pal=dict(i=p0,o=p1,u=p2,a=p3,w='fff9f1',s=p4,p=p5,r='bc4e62',m='ea7b80',t='fac7af')
    X={};width=2 if size==2 else 1
    def put(x,y,d):
        if d in pal:X[(x*sign,h+y)]=pal[d]
    def ink(x,y,lines):
        for iy,row in enumerate(lines):
            for ix,d in enumerate(row):put(x+ix,y-iy,d)
    for z in range((2 if size==2 else 1),(-5 if size==2 else -4),-1):
        lo=near-1-width+(1 if z<=-3 else 0)
        hi=far+1+int(t<57)
        if z<=-3:hi-=1
        for x in range(lo,hi+1):
            if z==2 and x>near+1 and x<far-1:continue
            put(x,z,'s' if z>(-4 if size==2 else -3) else 't')
    # Narrow the cheek at the chin, then let one lock fall into the skin tone.
    low=-4 if size==2 else -3
    if two:
        edge1=near-width-(1 if size!=2 else 0)
        edge2=far+1
        for x in range(edge1,edge2+1):
            put(x,low,'t' if x in (edge1,edge2) else 's')
        for x in range(near-2,far+2):
            if x<=near-1 or x>=far+1:put(x,low-1,'i')
            elif x in (near,far):put(x,low-1,'t')
            else:put(x,low-1,'t' if size==1 else 's')
    if t>35 and not two:
        for dx in (1,2):
            for z in (0,-1,-2):put(near+dx,z,'s')
    for x,flip,isfar in [(near,-sign,False)]+([(far,sign,True)] if two else []):
        closed=mood in (2,3) or (mood==1 and flip==1)
        if closed:
            if size!=2:
                ink(x-1,1,['   ',' ii','i  ','p  '] if mood!=3 else ['   ','i  ',' ii','p  '])
            else:
                ink(x-1 if isfar else x-2,2,['    ','    ',' ii ','i  i','p   '] if mood!=3 else ['    ','    ','i  i',' ii ','p   '])
        elif size==0:
            ink(x-1,1,['ii ','wo ','wu ','p  '] if not isfar else [' i ',' o ',' u ','  p'])
        elif size==1:
            ink(x-1,1,['ii ','io ','io ','pp '] if not isfar else [' i ',' i ',' i ',' pp'])
        else:
            ink(x-2 if not isfar else x-1,2,['iii ','iow ','sou ','sua ','p   '] if not isfar else ['ii ','wo ','ou ','ua ','  p'])
    if two:
        mouth=near+math.ceil((far-near)*.57)
        if mood==4:ink(mouth,-2,['r','m'] if size==2 else ['r'])
        elif mood==2:ink(mouth,-2,['rr','m '] if size==2 else ['r'])
        elif size==2 or mood==1:put(mouth,-2,'r')
    return X,min(1.,(t-3.)/7.,(87.-t)/12.)

def rest_gaze(kind,port,angle,mood,gaze):
    from .voxelart import tint
    yaw=math.remainder(angle,360.);sign=-1 if yaw<0 else 1
    t=abs(yaw)
    if t>107.:return None
    h,r,_,depth,ink,_,_,_,skin,pink=port
    small=kind=='PUFF';large=kind=='DETAIL'
    a=math.radians(t);delta=math.sin(a)*depth
    n=int(math.floor(delta-r*math.cos(a)+.5))
    f=int(math.floor(delta+r*math.cos(a)+.5))
    both=t<64. and f-n>=(4 if large else 3)
    if not both:f=n
    eye_width=2 if large else 1
    left=n-eye_width-1;right=f+(2 if t<48 else 1)
    stamps={}
    def paint(x,z,c):stamps[x*sign,z+h]=c
    low=-4 if large else -3
    for zz in range(low,3 if large else 2):
        q=int(zz==low)
        for xx in range(left+q,right+1-q):
            if zz==2 and xx>n+1 and xx<f-1:continue
            sharpen=zz==low and xx in (left+q,right-q)
            paint(xx,zz,'ffd0b5' if sharpen else skin)
    for o,flip,far in [(n,-sign,False)]+([(f,sign,True)] if both else []):
        iris=gaze[int(flip>0)]
        dark=tint(iris,ink,.48)
        spark=tint(iris,'97f7ff',.57)
        sw={'v':dark,'k':ink,'e':iris,'p':pink,'s':skin,'a':spark,'w':'fffefd'}
        tight=far and t>26
        closed=mood in (2,3) or (mood==1 and flip==1)
        if closed:
            if large:
                art=[' kk ','k  k','p   '] if mood!=3 else ['k  k',' kk ','p   ']
            else:
                art=[' kk','k  ','p  '] if mood!=3 else ['k  ',' kk','p  ']
            dx=-1 if not large else -2
            top=0
        elif large:
            art=[' kkk','kvwv','svee','seaa','spp '] if not tight else ['kk','wv','ve','ea',' p']
            dx=-2 if not tight else 0;top=2
        elif small:
            art=['kk','kv','kv','pp'] if not tight else ['k','v','v','p']
            dx=-1 if not far else 0;top=1
        else:
            art=['kk','vw','ew','p '] if not tight else ['k','v','e','p']
            dx=-1 if not far else 0;top=1
        for j,row in enumerate(art):
            for k,v in enumerate(row):
                if v in sw:paint(o+dx+k,top-j,sw[v])
    if both:
        mouth=round(.5*(n+f))
        if mood in (1,2,4) or large:paint(mouth,-2,'c25462')
        if mood==4:paint(mouth,-3,'fe8976')
    return stamps,min(1.,(107.-t)/11.)

def apply(visible,mask,screen,world,n,offset,count,pose,angle,port,kind,mood,gaze=None,eye_frame=None):
    rel=eye_frame[0] if eye_frame else angle+(math.degrees(pose['head'][0][2]) if pose else 0.)
    cue=rest_gaze(kind,port,rel,mood,gaze) if gaze else feature(kind,port,rel,mood)
    if not cue:return
    region,gain=cue
    selected=(visible>=offset)&(visible<offset+count)
    if not np.any(selected):return
    xo=(pose['head'][1][0]*math.cos(math.radians(angle))-pose['head'][1][1]*math.sin(math.radians(angle))) if pose else 0.
    gx=(mask[selected]%n)-n//2-int(round(xo))
    if eye_frame:
        _,origin,axis,scale=eye_frame
        px=mask[selected]%n-n//2-origin[0]
        py=mask[selected]//n-n//2-origin[1]
        gx=np.floor((axis[0]*px+axis[1]*py)/scale+.5).astype(np.int32)
    gz=world[visible[selected]-offset,2].astype(np.int32)
    lut=np.zeros((n,n,4),np.uint8)
    for (xx,z),color in region.items():
        if 0<=z<n and 0<=xx+n//2<n:lut[z,xx+n//2]=[*bytes.fromhex(color),255]
    target=lut[np.clip(gz,0,n-1),np.clip(gx+n//2,0,n-1)]
    if gaze:
        # Clear the physical front stencil only where a rotating face cell
        # was actually hit. Behind it the fringe, cap and ears remain intact.
        phys=world[visible[selected]-offset]
        old=(abs(phys[:,0])<=port[1]+2)&(phys[:,1]<-1)&(gz>=port[0]-3)&(gz<=port[0]+(2 if kind=='DETAIL' else 1))
        use=old&(target[:,3]==0)
        target[use]=[*bytes.fromhex(port[8]),255]
    present=target[:,3]>0
    dest=mask[selected][present]
    flat=screen.reshape(-1,4)
    # Stop the complexion and decals at the actual head silhouette.
    dx=dest%n
    exterior=(dx==0)|(dx==n-1)|(flat[(dest-1)%(n*n),3]==0)|(flat[(dest+1)%(n*n),3]==0)
    soft=target[present]
    soft[exterior,:3]=np.clip(np.rint(.15*soft[exterior,:3]+np.array([59,35,49],np.float32)),0,255).astype(np.uint8)
    flat[dest]=np.rint(soft*gain+flat[dest]*(1.-gain)).astype(np.uint8)
