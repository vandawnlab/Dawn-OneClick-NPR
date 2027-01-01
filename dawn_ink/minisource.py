# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only rest-mesh measurements for the universal miniature operator.
The converter neither looks up character IDs nor reads pre-fitted grid files.
The MMD coordinate convention is Z up, -Y forward.
"""
import math
import numpy as np
from . import bank, convert as cv, profiles, reflow

GROUPS=('body','armL','armR','footL','footR','head','trail')
DETAILS={'FACE','EYE','EXPRESSION','TEETH','SCLERA','MOUTH','INK'}
def read(seq,attr,size,dtype):
    data=np.empty(len(seq)*size,dtype=dtype)
    seq.foreach_get(attr,data)
    return data.reshape(len(seq),size) if size>1 else data

def srgb(v):
    x=np.clip(v,0.,1.)
    return np.where(x<.0031308,x*12.92,1.055*x**(1/2.4)-.055)

def sample(field,uv):
    y,x=field.shape[:2]
    i=(np.floor(uv[...,0]*x).astype(np.int64)%x)
    j=(np.floor(uv[...,1]*y).astype(np.int64)%y)
    return field[j,i]

def read_surface(img):
    # Tiny GLB palettes and packed color strips are valid UV sources.
    if min(img.size)>=24:return reflow.load_pixels(img)
    w,h=img.size
    if min(w,h)<1 or w*h>16777216 or len(img.pixels)!=w*h*4:raise ValueError('底色贴图不可读')
    from . import sdf2
    z=sdf2.pixels(img)
    if not np.isfinite(z).all():raise ValueError('底色贴图含无效数据')
    if img.alpha_mode=='NONE':z[:,:,3]=1.
    return z

def skeleton(ob):
    arm=ob.find_armature()
    if not arm:return {},None
    M=ob.matrix_world.inverted_safe()@arm.matrix_world
    bones=arm.data.bones
    def get(*keys):
        return next((bones.get(k) for k in keys if bones.get(k)),None)
    def point(*keys):
        b=get(*keys)
        return np.array(M@b.head_local,np.float32) if b else None
    def side(name,*aliases):
        return [point(name+'.'+tag,j+name,*[a+'.'+tag for a in aliases]) for tag,j in (('R','右'),('L','左'))]
    measurements={'head':point('頭','头','Head','head','mixamorig:Head'),
        'neck':point('首','脖','neck','Neck'),'eyes':side('目','eye','Eye'),
        'shoulder':side('腕','upper_arm','UpperArm'),'wrist':side('手首','hand','Hand'),
        'hip':side('足','thigh','UpperLeg'),'knee':side('ひざ','shin'),'ankle':side('足首','foot','Foot')}
    lo={}
    for names,label in [(('頭','头','Head','head'),'head'),(('腕','upper_arm','UpperArm'),'arm'),(('足','thigh','UpperLeg'),'foot'),
                        (('足D','thigh_deform'),'foot'),(('ひざD','knee_deform'),'foot'),(('足首D','ankle_deform'),'foot')]:
        ids=[]
        if label=='head':ids=[get(*names)]
        else:
            for tag,j in (('R','右'),('L','左')):ids.append(get(*[name+'.'+tag for name in names],j+names[0]))
        for b in ids:
            if b is None:continue
            key=label if label=='head' else label+('L' if (M@b.head_local).x<0 else 'R')
            lo[b.name]=GROUPS.index(key)
    # Edge width, vertex ordering and simulation masks are not skin weights.
    # Counting them as torso bones made skirts fall back to a foot or wrist.
    table=np.full(max(1,len(ob.vertex_groups)),-1,np.int8)
    for group in ob.vertex_groups:
        bone=bones.get(group.name)
        if bone is None:continue
        table[group.index]=0
        while bone:
            if any(k in bone.name.lower() for k in ('skirt','裙','後摆','后摆','スカート','cape','披风','マント')):
                table[group.index]=GROUPS.index('trail')
                break
            if bone.name in lo:
                table[group.index]=lo[bone.name];break
            bone=bone.parent
    if not lo:return measurements,None
    weight=np.zeros((len(ob.data.vertices),len(GROUPS)),np.float32)
    for v in ob.data.vertices:
        for g in v.groups:
            if g.group<len(table) and table[g.group]>=0:weight[v.index,table[g.group]]+=g.weight
    return measurements,weight

def mat_info(ob,slot):
    m=bank.origin(slot.material) if slot else None
    node=cv.inspect(m)[0] if m else None
    role=profiles.classify(ob,m,node) if m else 'GENERAL'
    if slot and cv.managed(slot.material):role=slot.material.get(cv.ROLE,role)
    from . import signals
    node=signals.surface(m,node)
    tex=reflow.base_tex(m) if m else None
    if not tex and node:tex=signals.image_path(signals.base(node))
    # Accept a single unambiguous base texture on other MMD add-on versions.
    if not tex and m and m.node_tree:
        imgs={n.image for n in m.node_tree.nodes if n.type=='TEX_IMAGE' and n.image and n.image.type=='IMAGE' and n.image.source in {'GENERATED','FILE'} and not n.mute and n.outputs[0].is_linked and n.image.colorspace_settings.name!='Non-Color'}
        if len(imgs)==1:tex=(next(iter(imgs)),'')
    alpha=1.
    col=tuple(m.diffuse_color[:3]) if m else (.45,.49,.67)
    if node:
        k=node.inputs.get('Alpha')
        if k and (not k.is_linked or node.type=='GROUP') and k.type=='VALUE':alpha=float(k.default_value)
        for n in ('Base Color','Diffuse Color','Color','MColor','底色','Albedo','基础色'):
            p=node.inputs.get(n)
            if p and p.type=='RGBA' and not p.is_linked:
                col=p.default_value[:3];break
    return role,tex,alpha,np.asarray(col,np.float32)

def data(ob):
    if ob is None or ob.type!='MESH' or ob.get('_di_grid_part'):
        raise ValueError('请在物体模式选择原始全身角色网格')
    me=ob.data
    if not 32<=len(me.vertices)<=1500000:raise ValueError('请选择一个完整的角色网格')
    tri=me.loop_triangles
    if not 1<=len(tri)<=2400000:raise ValueError('网格三角面数超出支持范围')
    v=read(me.vertices,'co',3,np.float32)
    if not np.isfinite(v).all():raise ValueError('坐标不完整')
    ind=read(tri,'vertices',3,np.int32)
    mi=read(tri,'material_index',1,np.int32)
    loops=read(tri,'loops',3,np.int32)
    sk,weights=skeleton(ob)
    slots=[mat_info(ob,s)for s in ob.material_slots] or [mat_info(ob,None)]
    mi=np.clip(mi,0,len(slots)-1)
    return fit(v,ind,loops,mi,sk,weights,slots,me)

def fit(v,ind,loops,mi,sk,weights,slots,me=None,shared_uv=None,allow_stub=False):
    ids=np.unique(mi)
    live=np.array([k[2]>.075 for k in slots],bool)[mi]
    names=np.array([k[0]for k in slots])[mi]
    if not live.any():raise ValueError('没有可见的材质面')
    def pts(q):
        use=live&np.isin(names,q)
        return v[np.unique(ind[use])] if use.any() else np.empty((0,3))
    eyes=pts(['EYE','SCLERA'])
    face=pts(['FACE'])
    hair=pts(['HAIR'])
    samplev=v[np.unique(ind[live])]
    low=samplev[:,2].min();high=samplev[:,2].max()
    H=float(high-low)
    if H<1.e-6 or np.ptp(samplev[:,0])<H*.055:raise ValueError('需要直立、面向 -Y 的全身网格')
    def avg(group,z):
        ts=[vec for vec in sk.get(group,[]) if vec is not None]
        return np.mean(ts,axis=0) if ts else np.array([0.,0.,low+z*H],np.float32)
    head=sk.get('head')
    eye=avg('eyes',.904)
    by_eye=len(eyes)>4 and np.ptp(eyes[:,2])<H*.16
    if by_eye:eye=eyes.mean(0)
    if head is None:head=np.array([eye[0],0.,eye[2]-H*.034])
    if not .50*H<head[2]-low<H*.985:raise ValueError('没有找到头部位置，请检查骨架方向')
    if not .001*H<eye[2]-head[2]<H*.13:eye=head+[0.,-.04*H,.035*H]
    height=float((eye[2]-low)/.914)
    unit=float(np.clip(np.ptp(face[:,0]) if len(face)>32 else .106*height,.09*height,.12*height))
    if not allow_stub and sk.get('head') is None and not len(face) and not len(eyes) and not len(hair):
        raise ValueError('没有识别出人形头部、眼睛或头发，请检查材质命名或骨架')
    chin=float(head[2]-.23*unit)
    chin=float(np.clip(chin,eye[2]-.78*unit,eye[2]-.47*unit))
    center=head.copy()
    if abs(center[0]-eye[0])<.25*unit:center[0]=eye[0]*.2+head[0]*.8
    face_key=float(eye[2]);L=chin-low
    default=[(.068,.005,.803),(.264,.006,.627),(.044,.0,.579)]
    joints={}
    for group,base in zip(('shoulder','wrist','hip'),default):
        vecs=sorted([q for q in sk.get(group,[]) if q is not None],key=lambda p:p[0])
        if len(vecs)!=2:
            vecs=[np.array([center[0]+s*height*base[0],center[1]+base[1]*height,low+base[2]*height])for s in (-1,1)]
        joints[group]=vecs
    zone=weights.argmax(1) if weights is not None else np.zeros(len(v),np.int32)
    off=v[:,0]-center[0]
    al=np.abs(off)
    region=(zone==0)
    fallback=region&(al>height*.091)&(v[:,2]>low+.515*height)&(v[:,2]<chin)
    weighted=weights is not None and float(np.max(weights))>.05
    if weighted:
        # Use geometric guesses only for truly unbound vertices on multipart imports.
        loose=weights.sum(axis=1)<.0001
        take=fallback&loose
        zone[take]=1+(off[take]>0)
    elif not any(np.any(zone==j) for j in (1,2)):zone[fallback]=1+(off[fallback]>0)
    if not any(np.any(zone==j)for j in (3,4)):
        use=(v[:,2]<low+.48*height)&(al<.108*height)&(zone!=6);zone[use]=3+(off[use]>0)
    zone[(v[:,2]>chin+.001*height)&(zone==0)]=5
    headmask=live&np.isin(names,['FACE','HAIR','SCLERA','INK','EYE','MOUTH','TEETH','EXPRESSION'])
    if headmask.any():
        q=np.unique(ind[headmask]);mask=v[q,2]>low+.27*height
        zone[q[mask]]=5
    zcen=v[ind,2].mean(1)
    nodraw=np.isin(names,list(DETAILS))&(zcen>=chin-.06*height)
    visible=live&~nodraw&~np.isin(names,['TRANSPARENT','SHADOW','FOG'])
    # Limit outliers from hidden props and accidentally floating triangles.
    if not visible.any():raise ValueError('没有检测到可用的衣物或头发')
    usev=np.unique(ind[visible])
    apex=float(np.max(v[usev,2]))
    uvmap=shared_uv if shared_uv is not None else {}
    for k in (ids if shared_uv is None else ()):
        tex=slots[k][1]
        channel=(tex[1] if tex else '')
        if channel in uvmap:continue
        layer=me.uv_layers.get(channel) if channel else me.uv_layers.active
        if layer is not None:
            uvmap[channel]=np.nan_to_num(read(layer.uv,'vector',2,np.float32))
        else:uvmap[channel]=None
    return dict(v=v,ind=ind,loops=loops,mi=mi,slots=slots,zone=zone,mid=center,base=float(low),H=height,
        apex=apex,chin=chin,eyes=face_key,unit=unit,joints=joints,live=live,visible=visible,uv=uvmap,
        rig=bool(sk.get('head') is not None),raw_count=len(ind),has_face=bool(len(face) or len(hair)))

def paint_points(src):
    """Barycentric surface samples at subcell spacing, without modifying the source."""
    pts=src['v'];ind=src['ind'];mi=src['mi'];slots=src['slots']
    U=src['unit'];chin=src['chin'];H=src['H']
    groups={}
    for k,(role,tex,alpha,color) in enumerate(slots):
        faces=np.flatnonzero((mi==k)&src['live'])
        if len(faces):groups.setdefault(tex[0] if tex else None,[]).append((k,faces))
    data=[];eyecol=[[],[]];seen=0;texcount=0;bad=0
    for img,seq in groups.items():
        field=None
        if img:
            try:field=read_surface(img);texcount+=1
            except (ValueError,RuntimeError,MemoryError):bad+=1
        encoded=bool(img and not img.is_float and img.colorspace_settings.name in {'sRGB','sRGB - Texture','Utility - sRGB - Texture'})
        def view(rgb):return np.clip(rgb,0.,1.) if encoded else srgb(rgb)
        for k,q in seq:
            role,tex,alpha,col=slots[k]
            uvs=src['uv'].get(tex[1] if tex else '')
            hasmap=field is not None and uvs is not None
            if role=='EYE' and hasmap:
                puv=uvs[src['loops'][q]].mean(1)
                eyes=sample(field,puv)
                for side in (0,1):
                    take=(pts[ind[q],0].mean(1)>src['mid'][0])==bool(side)
                    eyecol[side].append(view(eyes[take&(eyes[:,3]>.25),:3]))
            q=q[src['visible'][q]]
            if not len(q):continue
            if len(q)>320000:q=q[::math.ceil(len(q)/320000)]
            verts=pts[ind[q]]
            near=verts[:,:,2].mean(1)>chin-.073*H
            factor=np.where(near,44./U,132./H)
            length=np.max(np.linalg.norm(verts-np.roll(verts,1,1),axis=2),axis=1)
            steps=np.clip(np.ceil(length*factor).astype(np.int32),1,14)
            for n in np.unique(steps):
                which=q[steps==n]
                r0,r1=np.triu_indices(int(n)+1)
                vector=np.stack([n-r1,r1-r0,r0],1).astype(np.float32)+.27
                vector/=(float(n)+.81)
                count=len(which)*len(vector)
                if count>1050000:
                    vector=vector[::max(1,math.ceil(count/1050000))]
                ij=ind[which]
                xyz=np.einsum('va,fac->fvc',vector,pts[ij]).reshape(-1,3)
                # Barycentric vote separates the sleeve from the body at the cuff.
                zones=src['zone'][ij[:,np.argmax(vector,1)]].reshape(-1)
                if hasmap:
                    uv=np.einsum('va,fac->fvc',vector,uvs[src['loops'][which]]).reshape(-1,2)
                    raw=sample(field,uv)
                    show=raw[:,3]>.29
                    if show.mean()<.002:continue
                    xyz=xyz[show];zones=zones[show]
                    color=view(raw[show,:3])
                else:
                    color=np.repeat(srgb(col)[None,:],len(xyz),0)
                if not len(xyz):continue
                data.append((xyz,zones,color.astype(np.float32),np.full(len(xyz),role=='HAIR',bool)))
                seen+=len(xyz)
                if seen>4200000:raise ValueError('采样量过大，请先精简网格或单独选择人物')
        del field
    if not data:raise ValueError('贴图中没有不透明角色区域')
    def iris(arr):
        default=np.array([.23,.31,.54])
        if not arr:return default
        t=np.concatenate(arr)
        if not len(t):return default
        weight=.15+np.ptp(t,axis=1)*1.7-abs(.52-t.mean(1))
        return np.median(t[weight>=np.quantile(weight,.65)],axis=0)
    src['irises']=[iris(e)for e in eyecol]
    src['samples']=tuple(np.concatenate(a) for a in zip(*data))
    src['texcount']=texcount;src['unreadable']=bad
    return src
