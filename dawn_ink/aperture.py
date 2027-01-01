# SPDX-License-Identifier: GPL-3.0-or-later
"""Project the active camera and evaluated iris geometry into the sprite raster."""
import bpy,numpy as np
from . import expressions

def project(context,ob,w,h):
    sc=context.scene
    if not sc.camera or not ob or ob.type!='MESH':return
    if sc.camera.data.type not in {'PERSP','ORTHO'}:return
    dg=context.evaluated_depsgraph_get()
    cam=sc.camera.evaluated_get(dg)
    ev=ob.evaluated_get(dg)
    mesh=ev.data
    if not mesh or not len(mesh.vertices):return
    proj=cam.calc_matrix_camera(dg,x=int(w),y=int(h),scale_x=sc.render.pixel_aspect_x,scale_y=sc.render.pixel_aspect_y)
    transform=np.asarray(proj@cam.matrix_world.normalized().inverted_safe()@ev.matrix_world,dtype=np.float32)
    v=np.empty((len(mesh.vertices),3),np.float32)
    mesh.vertices.foreach_get('co',v.ravel())
    xy=v@transform[:2,:3].T+transform[:2,3]
    clip=v@transform[3,:3]+transform[3,3]
    xy=((xy/np.maximum(1.e-7,clip[:,None]))+1.)*np.asarray((w/2,h/2),np.float32)
    xy[clip<=0]=np.nan
    return ev,mesh,xy

def coverage(context,objects):
    r=context.scene.render
    w,h=r.resolution_x,r.resolution_y
    if not context.scene.camera:return 1.
    spans=[]
    for ob in objects:
        result=project(context,ob,w,h)
        if result is None:continue
        v=result[2][:,1]
        v=v[np.isfinite(v)]
        if len(v):spans.extend([v.min()/h,v.max()/h])
    if not spans:return 1.
    return float(np.clip(min(1.,max(spans))-max(0.,min(spans)),.05,1.))

def marks(context,ob,w,h):
    result=project(context,ob,w,h)
    if not result:return None
    ev,mesh,xy=result
    attr=mesh.attributes.get('di_face_uv_03')
    if not attr or attr.data_type!='FLOAT_VECTOR' or attr.domain!='POINT':return None
    groups={i:sl.material.get('_di_role') for i,sl in enumerate(ev.material_slots)if sl.material}
    chosen={i for i,r in groups.items() if r in {'EYE','MOUTH'}}
    eye,mouth=set(),set()
    if not any(r=='EYE' for r in groups.values()):return None
    for p in mesh.polygons:
        j=p.material_index
        if j in chosen:
            (eye if groups[j]=='EYE' else mouth).update(p.vertices)
    if len(eye)<6:return None
    uv=np.empty((len(mesh.vertices),3),np.float32)
    attr.data.foreach_get('vector',uv.ravel())
    eyes=[]
    for side in (True,False):
        ids=np.asarray([k for k in eye if (uv[k,0]<.5)==side and .12<uv[k,1]<.86],np.int32)
        if len(ids)<3:return None
        pts=xy[ids]
        mid=(np.percentile(pts,2,axis=0)+np.percentile(pts,98,axis=0))*.5
        if not (0<mid[0]<w and 0<mid[1]<h):return None
        eyes.append([float(v) for v in mid])
    (x0,y0),(x1,y1)=eyes
    if x1-x0<4. or abs(y1-y0)>.48*(x1-x0):return None
    closed=[0.,0.]
    lip=0.
    for k,cat in expressions.recognized(ob):
        if k.mute or k.value<=.001:continue
        if cat in {'BLINK','JOY'}:
            closed=[max(a,k.value) for a in closed]
        elif cat=='WINK':
            name=expressions.norm(k.name)
            side=0 if any(name.endswith(t)for t in ('右','right','r')) else 1
            closed[side]=max(closed[side],k.value)
        elif cat in {'LAUGH','OPEN','ROUND'}:lip=max(lip,k.value)
    lips=None
    if mouth:
        pts=xy[sorted(mouth)]
        lips=[float(v) for v in ((np.percentile(pts,5,axis=0)+np.percentile(pts,95,axis=0))*.5)]
        if not all(np.isfinite(lips)):lips=None
    return dict(eyes=eyes,closed=closed,mouth=lips,open=lip)
