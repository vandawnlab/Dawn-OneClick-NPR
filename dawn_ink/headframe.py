# SPDX-License-Identifier: GPL-3.0-or-later
"""Face-locked projection on deformed meshes without writing to source geometry."""
import bpy
from mathutils import Vector
from .shaders import new,put

UV='di_face_uv_03'
LIGHT='di_head_angles_03'
FLOW='di_flow_03'
HAIR='di_crown_04'
SHADOW='di_bangs_03'
FRONTS={'NY':(0,-1,0),'PY':(0,1,0),'NX':(-1,0,0),'PX':(1,0,0)}
def clusters(ob,slot,ids,r,f):
    """Prefer temples and the forehead, excluding vertices moved by facial keys.
    Save rest-space statistics as numbers, never a dependency on the undeformed mesh.
    """
    import numpy as np
    if len(ids)<36:return None
    mesh=ob.data
    basis=np.asarray([r,(0,0,1),f],np.float64)
    vertices=np.array([mesh.vertices[i].co[:]for i in ids],np.float64)
    faces=np.array([p.center[:]for p in mesh.polygons if p.material_index==slot],np.float64)@basis.T
    lower=faces.min(0);span=faces.max(0)-lower
    if min(span)<1.e-6 or not .38<span[1]/span[0]<2.3:return None
    points=(vertices@basis.T-lower)/span
    penalty=np.zeros(len(ids))
    keys=mesh.shape_keys
    if keys and len(mesh.vertices)<=350000:
        buf=np.empty(3*len(mesh.vertices),np.float32)
        for key in list(keys.key_blocks)[1:65]:
            if len(key.data)!=len(mesh.vertices):continue
            key.data.foreach_get('co',buf)
            delta=(buf.reshape(-1,3)[ids]-vertices)/span[0]
            penalty=np.maximum(penalty,np.sum(delta*delta,axis=1))
    packs=[];pivots=[]
    for focus in ((.062,.61,.52),(.938,.61,.52),(.5,.936,.67)):
        delta=(points-np.asarray(focus))*[1.,1.,.38]
        score=(delta**2).sum(axis=1)+np.minimum(penalty*240.,.5)
        keep=np.argsort(score,kind='stable')[:min(6,max(3,len(ids)//48))]
        packs.append(tuple(ids[i]for i in keep))
        pivots.append(Vector(vertices[keep].mean(axis=0)))
    a,b,c=pivots
    side=b-a
    plane=side.cross(c-a)
    if side.length<span[0]*.43 or plane.length<span[0]*span[1]*.084:return None
    scale=side.length
    side.normalize();plane.normalize()
    vertical=plane.cross(side)
    def coeff(v):return tuple(float(v.dot(k))for k in (side,plane,vertical))
    calib=tuple((lower-basis@np.asarray(a))/scale),tuple(span/scale)
    return tuple(packs),coeff(r),coeff(f),calib

def landmarks(ob,slot,s):
    from . import outline,overlays,normals
    # Anchor indices are only safe on topology-preserving, evaluated meshes.
    for mod in ob.modifiers:
        if mod in (outline.modifier(ob),overlays.mod_for(ob),normals.modifier(ob)):
            continue
        if mod.show_render and mod.type not in {'ARMATURE','CAST','CORRECTIVE_SMOOTH','CURVE','DISPLACE',
             'HOOK','LAPLACIANDEFORM','LAPLACIANSMOOTH','LATTICE','MESH_DEFORM','SHRINKWRAP',
             'SIMPLE_DEFORM','SMOOTH','SURFACE_DEFORM','WARP','WAVE','WEIGHTED_NORMAL',
             'NORMAL_EDIT','DATA_TRANSFER','UV_WARP','UV_PROJECT','VERTEX_WEIGHT_EDIT',
             'VERTEX_WEIGHT_MIX','VERTEX_WEIGHT_PROXIMITY','CLOTH','SOFT_BODY'}:
            return None
    f=Vector(FRONTS[s.sdf_front])
    r=Vector((0,0,1)).cross(f)
    verts=ob.data.vertices
    ids=sorted({v for p in ob.data.polygons if p.material_index==slot for v in p.vertices})
    if len(ids)<3:return None
    if getattr(s,'motion_shadows',True):
        result=clusters(ob,slot,ids,r,f)
        if result:return result
    a=min(ids,key=lambda i:verts[i].co.dot(r))
    b=max(ids,key=lambda i:verts[i].co.dot(r))
    c=max(ids,key=lambda i:verts[i].co.z)
    side=verts[b].co-verts[a].co
    plane=side.cross(verts[c].co-verts[a].co)
    if side.length<1e-6 or plane.length<side.length_squared*.025:return None
    side.normalize()
    plane.normalize()
    vertical=plane.cross(side)
    def coeff(v):
        return tuple(round(v.dot(k),7) for k in (side,plane,vertical))
    return ((a,b,c),coeff(r),coeff(f))

def attach(g,geo,indices,hairs,s,ob,frame,sel,eye=-1,external=(),crown=None):
    counter=[0]
    def node(typ,label='',row=0):
        counter[0]+=1
        i=counter[0]-1
        return new(g,typ,-3700+(i%13)*220,-1120-(i//13)*410-row*30,label)
    def val(n,idx,value):
        put(g,n.inputs[idx],value)
    def vec(op,a,b=None,title=''):
        n=node('ShaderNodeVectorMath',title)
        n.operation=op
        val(n,0,a)
        if b is not None:val(n,'Scale' if op=='SCALE' else 1,b)
        return n.outputs[1 if op in ('DOT_PRODUCT','LENGTH') else 0]
    def xyz(a,b,c,title=''):
        n=node('ShaderNodeCombineXYZ',title)
        for j,t in enumerate((a,b,c)):val(n,j,t)
        return n.outputs[0]
    def store(geo,name,v):
        n=node('GeometryNodeStoreNamedAttribute',name)
        n.data_type='FLOAT_VECTOR'
        n.domain='POINT'
        val(n,'Geometry',geo)
        n.inputs['Name'].default_value=name
        val(n,'Value',v)
        return n.outputs[0]
    def dot(a,b):return vec('DOT_PRODUCT',a,b)
    def norm(a):return vec('NORMALIZE',a)
    pos=node('GeometryNodeInputPosition').outputs[0]
    calibrated=None
    if frame:
        ids,rv,fv=frame[:3]
        if len(frame)>3:
            calibrated=frame[3]
            g['_di_anchors']=sum(map(len,ids))
        def sample(k):
            if isinstance(k,tuple):
                pts=[sample(i)for i in k]
                while len(pts)>1:
                    pts=[vec('ADD',pts[j],pts[j+1]) if j+1<len(pts)else pts[j] for j in range(0,len(pts),2)]
                return vec('SCALE',pts[0],1./len(k),'头部跟踪 · 区域中心')
            n=node('GeometryNodeSampleIndex','跟踪头部锚点')
            n.data_type='FLOAT_VECTOR'
            n.domain='POINT'
            val(n,'Geometry',geo)
            val(n,'Value',pos)
            n.inputs['Index'].default_value=k
            return n.outputs[0]
        a,b,c=map(sample,ids)
        anchor=a
        side=norm(vec('SUBTRACT',b,a))
        plane=norm(vec('CROSS_PRODUCT',side,vec('SUBTRACT',c,a)))
        vertical=vec('CROSS_PRODUCT',plane,side)
        def rebuild(co):
            parts=[vec('SCALE',v,w) for v,w in zip((side,plane,vertical),co) if abs(w)>.0000001]
            base=parts.pop()
            for v in parts:base=vec('ADD',base,v)
            return norm(base)
        right,forward=rebuild(rv),rebuild(fv)
        up=norm(vec('CROSS_PRODUCT',forward,right))
    else:
        f=FRONTS[s.sdf_front]
        forward=xyz(*f)
        right=xyz(-f[1],f[0],0)
        up=xyz(0,0,1)
    from .sunlink import resolve,positional
    bound=resolve(s)
    def to_head(bound,title):
        if positional(bound):
            # Keep a single direction over the face. Sampling the moving cheek
            # centroid avoids shadows swimming on each small triangle. The
            # relative object-info transform also accounts for parent transforms.
            src=node('GeometryNodeObjectInfo','光源相对位置')
            src.transform_space='RELATIVE'
            val(src,'Object',bound)
            if crown:
                origin=anchor
                for v,low,width in zip((right,up,forward),crown['low'],crown['span']):
                    origin=vec('ADD',origin,vec('SCALE',v,low+.5*width))
            else:
                focus=node('GeometryNodeAttributeStatistic','变形后的脸部中心')
                focus.data_type='FLOAT_VECTOR'
                focus.domain='FACE'
                val(focus,'Geometry',geo)
                val(focus,'Selection',sel)
                val(focus,'Attribute',pos)
                origin=focus.outputs['Mean']
            delta=vec('SUBTRACT',src.outputs['Location'],origin,'脸部中心指向光源')
            guard=node('ShaderNodeMath','光源与脸部中心重合')
            guard.operation='LESS_THAN'
            val(guard,0,vec('LENGTH',delta))
            val(guard,1,1.e-7)
            light=norm(vec('ADD',delta,vec('SCALE',forward,guard.outputs[0])))
        else:
            info=node('GeometryNodeObjectInfo','受光物体空间')
            info.transform_space='ORIGINAL'
            val(info,'Object',node('GeometryNodeSelfObject').outputs[0])
            inv=node('FunctionNodeInvertRotation')
            val(inv,0,info.outputs['Rotation'])
            world=s.direction
            if bound:
                src=node('GeometryNodeObjectInfo',title+' · 追踪旋转')
                src.transform_space='ORIGINAL'
                src.inputs['Object'].default_value=bound
                toworld=node('FunctionNodeRotateVector')
                val(toworld,0,(0.,0.,1.))
                val(toworld,1,src.outputs['Rotation'])
                world=toworld.outputs[0]
            tolocal=node('FunctionNodeRotateVector','光源 → 局部')
            val(tolocal,0,world)
            val(tolocal,1,inv.outputs[0])
            light=norm(tolocal.outputs[0])
        return light
    light=to_head(bound,'主光')
    # Evaluate bounds in the tracked frame. Head yaw does not shrink the UV span.
    if crown:
        rel=vec('SUBTRACT',pos,anchor,'独立发片锚点')
        xy=xyz(dot(rel,right),dot(rel,up),dot(rel,forward),'同骨架头部投影')
        lower=tuple(crown['low'])
        span=tuple(crown['span'])
    else:
        rel=vec('SUBTRACT',pos,anchor,'头部局部原点') if calibrated else pos
        xy=xyz(dot(rel,right),dot(rel,up),dot(rel,forward),'头部正投影')
        stat=node('GeometryNodeAttributeStatistic','主脸投影范围')
        stat.data_type='FLOAT_VECTOR'
        stat.domain='FACE'
        val(stat,'Geometry',geo)
        val(stat,'Selection',sel)
        val(stat,'Attribute',xy)
        lower=stat.outputs['Min']
        span=stat.outputs['Range']
        if calibrated:
            length=vec('LENGTH',vec('SUBTRACT',b,a),title='两侧锚点间距')
            # Constrain slowly varying expression extents in the head basis.
            # Eye and mouth landmarks still sample the actual animated geometry.
            def stable(v,base):
                return vec('ADD',vec('SCALE',v,.075),
                           vec('SCALE',tuple(float(x)*.925 for x in base),length),'抑制表情引起的投影漂移')
            lower=stable(lower,calibrated[0])
            span=stable(span,calibrated[1])
    uv=vec('DIVIDE',vec('SUBTRACT',xy,lower),span)
    uv=vec('ADD',vec('MULTIPLY',uv,(1.,1.,0.)),(0.,0.,1.),'头部 UV 与有效位')
    geo=store(geo,UV,uv)
    geo=store(geo,LIGHT,xyz(dot(light,right),dot(light,forward),dot(light,up),'头部空间光向'))
    if s.lighting=='MULTI':
        for prop,label in (('light_fill','补光'),('light_local','局部光')):
            extra=getattr(s,prop)
            if extra:
                source=to_head(extra,label)
                geo=store(geo,LIGHT+'_'+prop,xyz(dot(source,right),dot(source,forward),dot(source,up),label+' · 头部空间'))
    geo=store(geo,FLOW,up)
    # Stable volumes for the broad cel shadow only. An independent field keeps
    # painted locks, highlights, inner ink, normals and silhouette untouched.
    if hairs:
        lateral=dot(span,(1.,0.,0.))
        offset=vec('MULTIPLY',span,(.5,.64,1.))
        pivot=vec('SUBTRACT',vec('ADD',lower,offset),vec('SCALE',(0.,0.,.52),lateral))
        d=vec('MULTIPLY',vec('SUBTRACT',xy,pivot),(1.,.79,.91),'头发整体受光体积')
        dx,dy,dz=(dot(d,q) for q in ((1.,0.,0.),(0.,1.,0.),(0.,0.,1.)))
        axis=norm(vec('ADD',vec('ADD',vec('SCALE',right,dx),vec('SCALE',up,dy)),vec('SCALE',forward,dz)))
        gate=node('ShaderNodeMapRange','向下保留发尾细节')
        gate.interpolation_type='SMOOTHSTEP'
        gate.clamp=True
        for j,t in enumerate((dot(uv,(0.,1.,0.)),.05,.52,0.,1.)):val(gate,j,t)
        geo=store(geo,HAIR,vec('SCALE',axis,gate.outputs[0]))
        # Store unwrapped axes as vectors. Interpolate first, atan2 in the
        # shader. A direct angular UV would cast a dotted seam behind the head.
        if s.hair_v2 and s.trace_mode!='OFF':
            geo=store(geo,'di_lock_07',xyz(dx,dot(vec('SUBTRACT',xy,pivot),(0.,0.,1.)),dot(uv,(0.,1.,0.))))
        if s.hair_v2 and s.pen_enable:
            # Angular position around the animated head. Prevent the streaks
            # collapsing into a vertical line on the outer rim of a lock.
            angle=node('ShaderNodeMath','头部圆周坐标')
            angle.operation='ARCTAN2'
            val(angle,0,dx)
            val(angle,1,dot(vec('ADD',d,vec('SCALE',(0.,0.,.14),lateral)),(0.,0.,1.)))
            a=node('ShaderNodeMath','头发笔触横坐标')
            a.operation='MULTIPLY_ADD'
            val(a,0,angle.outputs[0]);val(a,1,.318309886);val(a,2,.5)
            geo=store(geo,'di_stroke_06',xyz(a.outputs[0],dot(uv,(0.,1.,0.)),1.))
    if eye>=0:
        match=node('ShaderNodeMath','虹膜范围')
        match.operation='COMPARE'
        val(match,0,node('GeometryNodeInputMaterialIndex').outputs[0])
        val(match,1,eye)
        val(match,2,.01)
        e=node('GeometryNodeAttributeStatistic','随表情变化的眼部高度')
        e.data_type='FLOAT_VECTOR'
        e.domain='FACE'
        val(e,'Geometry',geo)
        val(e,'Selection',match.outputs[0])
        val(e,'Attribute',xy)
        q=vec('DIVIDE',vec('SUBTRACT',xy,e.outputs['Min']),e.outputs['Range'])
        geo=store(geo,'di_eyes_03',vec('ADD',vec('MULTIPLY',q,(1.,1.,0.)),(0.,0.,1.)))
        def op(code,a,b):
            n=node('ShaderNodeMath')
            n.operation=code
            val(n,0,a);val(n,1,b)
            return n.outputs[0]
        def components(q):
            sp=node('ShaderNodeSeparateXYZ')
            val(sp,0,q)
            return sp.outputs
        lx=components(uv)[0]
        def iris_half(side):
            cmp=op(side,lx,.5)
            eye_stat=node('GeometryNodeAttributeStatistic','单侧虹膜范围')
            eye_stat.data_type='FLOAT_VECTOR'
            eye_stat.domain='FACE'
            val(eye_stat,'Geometry',geo)
            val(eye_stat,'Selection',op('MULTIPLY',cmp,match.outputs[0]))
            val(eye_stat,'Attribute',xy)
            width,height,_=components(eye_stat.outputs['Range'])
            good=op('MULTIPLY',op('GREATER_THAN',width,1e-7),op('GREATER_THAN',height,1e-7))
            ex,ey,_=components(vec('DIVIDE',vec('SUBTRACT',xy,eye_stat.outputs['Min']),eye_stat.outputs['Range']))
            return vec('SCALE',xyz(ex,ey,good),cmp)
        both=vec('ADD',iris_half('LESS_THAN'),iris_half('GREATER_THAN'))
        geo=store(geo,'di_iris_04',both)
        if s.brow_enable:
            geo=store(geo,'di_forward_05',forward)

    if crown:return geo
    draft=geo
    if indices and s.bangs and (hairs or external or s.bangs_object or s.bangs_group) and ob!=s.bangs_object:
        from . import fringe
        tracked_scale=vec('LENGTH',span,title='投影长度跟随头部坐标')
        opts=dict(forward=forward,up=up,projection=(uv,xy,span,vec('ADD',lower,span)),external=external)
        geo=fringe.build(g,geo,indices,hairs,s,light,tracked_scale,**opts)
        draft=fringe.build(g,draft,indices,hairs,s,light,tracked_scale,preview=True,**opts) if s.bangs_precision!='ZERO' or s.bangs_feather>1.e-5 else geo
    if s.brow_enable and eye>=0 and hairs:
        from . import brow
        geo=brow.project(g,geo,ob,hairs,s,forward,dot(stat.outputs['Range'],(1.,0.,0.)))
    from . import speed
    return speed.choose(g,geo,draft)
