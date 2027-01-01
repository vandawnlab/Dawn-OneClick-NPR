# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a model-relative signed distance texture from the undeformed face.

Measure once when applying. Projection, angle selection, ray tests and posing
run in native Blender nodes. Never write attributes to the PMX mesh.
"""
import hashlib
import bpy
import numpy as np
from .headframe import FRONTS

SCHEMA = 'di04.a'
SIDE = 512

def measure(ob, main, eyes, mouth, front):
    # Use the same face-center bounds as the live Attribute Statistic node.
    f=np.array(FRONTS[front],dtype=float)
    transform=np.array([(-f[1],f[0],0.),(0.,0.,1.),f]).T
    mesh=ob.data
    keep={main,*eyes,*mouth}
    ids={k:set() for k in keep}
    centers=[]
    for poly in mesh.polygons:
        i=poly.material_index
        if i in keep:
            ids[i].update(poly.vertices)
            if i==main:centers.append(poly.center[:])
    if len(centers)<22 or len(ids[main])<20:return None
    cen=np.array(centers)@transform
    lo,hi=cen.min(0),cen.max(0)
    size=hi-lo
    if min(size[:2])<1.e-6 or not .34<size[0]/size[1]<2.4:return None
    def points(index):
        return (np.array([mesh.vertices[i].co[:] for i in sorted(ids[index])])@transform-lo)/np.array([*size[:2],size[0]])
    def bound(x,a,b):return float(np.clip(x,a,b))
    face=points(main)
    if not np.isfinite(face).all():return None
    # Find a two-eye material with substantial interocular separation. Ignore decals.
    selections=[]
    for i in eyes:
        if len(ids[i])<6:continue
        eye=points(i)
        q1,q2=eye.min(0),eye.max(0)
        center=(q1+q2)/2.
        if not (.17<q2[0]-q1[0]<1.23 and .19<center[1]<.83):continue
        both=[eye[eye[:,0]<.5],eye[eye[:,0]>=.5]]
        if min(map(len,both))<3:continue
        spans=[np.ptp(side,axis=0) for side in both]
        # Keep the larger iris even when pupil and catchlight use separate slots.
        selections.append((sum(a[0]*a[1] for a in spans),i,center,both))
    eye_y=.46
    eye_i=-1
    eye_span=.48
    if selections:
        _,eye_i,ec,pair=max(selections,key=lambda it:it[0])
        eye_y=bound(ec[1],.25,.71)
        eye_span=bound(np.mean(pair[1][:,0])-np.mean(pair[0][:,0]),.18,.72)
    mouth_y=eye_y*.37
    for i in mouth:
        if len(ids[i])<4:continue
        q=points(i)
        my=np.median(q[q[:,2]>=np.percentile(q[:,2],75),1])
        if .045<my<eye_y-.11:
            mouth_y=float(my)
            break
    # Nose tip = most forward point between mouth and eyes in the centre strip.
    c=face[(abs(face[:,0]-.5)<.085)&(face[:,1]>mouth_y+.028)&(face[:,1]<eye_y-.026)]
    if not len(c):return None
    tip=c[c[:,2].argmax()]
    nx=bound(tip[0],.47,.53)
    ny=bound(tip[1],mouth_y+.036,eye_y-.037)
    if abs(nx-.5)<.012:nx=.5
    cheek=face[(abs(face[:,0]-.5)>.115)&(abs(face[:,0]-.5)<.27)&(abs(face[:,1]-ny)<.099)]
    protrusion=bound(tip[2]-np.percentile(cheek[:,2],89),.018,.20) if len(cheek) else .084
    # Recover a smooth jaw and cheek width profile rather than using the bounding box.
    def width_at(y):
        z=np.abs(face[:,1]-y)
        x=2.*np.abs(face[:,0]-.5)
        w=x-2.1*z
        return bound(np.mean(np.sort(w)[-min(5,len(w)):]),.065,1.1)
    chin=width_at(mouth_y*.62)
    jaw=width_at(mouth_y)
    cheek_w=width_at(ny)
    brow=width_at(eye_y+.13)
    aspect=bound(size[0]/size[1],.6,1.45)
    relief=bound(protrusion*.37,.016,.068)
    # Normalized left-light terminator. Right-light evaluation mirrors the SDF.
    contour=[(.5-.123*jaw,-.28),(.5-.105*jaw,.004),(.5-.098*chin,mouth_y*.57),
             (.5-.054*jaw,mouth_y),(.496,mouth_y+.43*(ny-mouth_y)),
             (.504+.022*cheek_w,ny-.30*(ny-mouth_y)),(.512+relief*.47,ny-.012),
             (.5-relief*.60,ny+.008),(.49-relief,ny+.30*(eye_y-ny)),
             (.503,ny+.62*(eye_y-ny)),(.504+.105*eye_span,eye_y-.008),
             (.508+.14*eye_span,eye_y+.061),(.5+.065*brow,eye_y+.128),
             (.5+.035*brow,eye_y+.19),(.513+.035*(aspect-1),.86),(.478,1.3)]
    pts=[]
    for x,y in contour:
        if pts and y<=pts[-1][1]+.003:continue
        pts.append((round(float(x),5),round(float(y),5)))
    signature=hashlib.sha256((SCHEMA+repr(pts)).encode()).hexdigest()[:16]
    return dict(pts=pts,signature=signature,nx=nx,ny=ny,eye=eye_i,eye_y=eye_y,
        eyes=eye_span,mouth=mouth_y,aspect=aspect,relief=protrusion,jaw=jaw,
        name=ob.name.removesuffix('_mesh'),slot=main,
        geometry=face.astype(np.float32),indices=sorted(ids[main]))

def distance_field(points,n=SIDE):
    xy=(np.arange(n,dtype=np.float32)+.5)/n
    x,y=xy[None,:],xy[:,None]
    pts=np.array(points,dtype=np.float32)
    distance=np.full((n,n),10.,dtype=np.float32)
    for a,b in zip(pts,pts[1:]):
        ux,uy=b-a
        dx,dy=x-a[0],y-a[1]
        t=np.clip((dx*ux+dy*uy)/(ux**2+uy**2),0,1)
        np.minimum(distance,(dx-ux*t)**2+(dy-uy*t)**2,out=distance)
    direction=np.interp(xy,pts[:,1],pts[:,0])[:,None]-x
    return np.clip(.5+np.copysign(np.sqrt(distance),direction),0.,1.).astype(np.float32)

def get_image(fit):
    key=fit['signature']
    for im in bpy.data.images:
        if (not im.library and im.get('_di_fit')==key and tuple(im.size)==(SIDE,SIDE)
                and im.colorspace_settings.name=='Non-Color' and im.packed_file):
            return im
    pixels=np.ones((SIDE,SIDE,4),dtype=np.float32)
    pixels[:,:,:3]=distance_field(fit['pts'])[:,:,None]
    im=bpy.data.images.new('DI · SDF '+key[:5]+' · '+fit['name'][:25],width=SIDE,height=SIDE,alpha=False)
    try:
        im.colorspace_settings.name='Non-Color'
        im.pixels.foreach_set(pixels.ravel())
        im.update()
        im.pack()
        im['_di_fit']=key
        im['_di_fit_schema']=SCHEMA
        im['_di_nose_y']=fit['ny']
        im['_di_eyes_y']=fit['eye_y']
        im['_di_jaw']=fit['jaw']
        return im
    except Exception:
        bpy.data.images.remove(im)
        raise

def prepare(plan,s):
    from . import convert,profiles
    from collections import defaultdict
    groups=defaultdict(dict)
    for item in plan:
        groups[item.obj][item.idx]=item.role
    found={}
    if not s.mmd_face:return found
    for ob,roles in groups.items():
        if not any(role=='FACE' for role in roles.values()):continue
        for i,slot in enumerate(ob.material_slots):
            if i in roles or not slot.material:continue
            m=slot.material
            roles[i]=m.get(convert.ROLE) if convert.managed(m) else profiles.classify(ob,m,convert.inspect(m)[0])
        def which(k):return [i for i,r in roles.items() if r==k]
        weight={i:0 for i in which('FACE')}
        for p in ob.data.polygons:
            if p.material_index in weight:weight[p.material_index]+=1
        main=max(weight,key=weight.get)
        fit=measure(ob,main,which('EYE'),which('MOUTH'),s.sdf_front)
        if fit:
            if s.sdf_mode=='FIT':
                if s.sdf_dual:
                    from . import sdf2
                    fit['image']=sdf2.generate(ob,fit,s)
                    if s.face_act:
                        from . import expressions
                        expressions.prepare(ob,fit,s)
                else:
                    fit['image']=get_image(fit)
            found[ob]=fit
    return found
