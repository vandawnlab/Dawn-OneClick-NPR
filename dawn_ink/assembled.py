# SPDX-License-Identifier: GPL-3.0-or-later
"""Read each component into a shared coordinate frame without editing Blender IDs."""
from collections import defaultdict
import numpy as np
from . import assembly,bank,convert,identity,minisource as ms,profiles,signals

def region_ids(ob,me,offset,slots,faces,indices):
    tagmap=defaultdict(list)
    for tag in identity.tags(ob.name):
        tagmap[tag].append(np.arange(offset,offset+len(me.vertices),dtype=np.int32))
    for i,slot in enumerate(slots):
        m=bank.origin(slot.material) if slot else None
        labels=identity.tags(m.name) if m else ()
        if not labels:continue
        used=indices[faces==i]
        if len(used):
            used=np.unique(used)+offset
            for name in labels:tagmap[name].append(used)
    group={g.index:t for g in ob.vertex_groups if (t:=identity.tags(g.name))}
    if group:
        extras=defaultdict(list)
        for v in me.vertices:
            for g in v.groups:
                if g.group in group and g.weight>.099:
                    for tag in group[g.group]:extras[tag].append(v.index+offset)
        for tag,seq in extras.items():tagmap[tag].append(np.asarray(seq,dtype=np.int32))
    return tagmap

def data(C,parts,mode=None,roles=None):
    if not parts:raise ValueError('没有找到可用部件')
    s=C.scene.dawn_ink
    mode=mode or s.figure_mode
    if roles is None:roles={}
    detect=signals.Analyzer(parts) if s.smart_slots else None
    lead=parts[0]
    is_mmd=any(getattr(o,'mmd_type',None)=='MESH' or
        any(sl.material and (m:=bank.origin(sl.material)) and m.node_tree and m.node_tree.nodes.get('mmd_shader')for sl in o.material_slots)for o in parts)
    # MMD retains neutral proportions and morphs. Evaluate other formats to resolve
    # glTF inverse bind transforms and object-level modifiers in a single depsgraph.
    rest=is_mmd
    dg=None if rest else C.evaluated_depsgraph_get()
    geom=[];slots=[];offset=corner=total=0;regions=defaultdict(list)
    sk={};weights=[];mapped=False
    ref=np.array(lead.matrix_world.to_3x3().normalized()) if rest else np.eye(3)
    if abs(np.linalg.det(ref))<.0001:ref=np.eye(3)
    origin=np.array(lead.matrix_world.translation) if rest else None
    pieces=[]
    for ob in parts:
        actual=ob if rest else ob.evaluated_get(dg)
        me=actual.data
        if not len(me.vertices)or not len(me.polygons):continue
        m=np.asarray(actual.matrix_world)
        tri=me.loop_triangles
        if len(me.vertices)+offset>1800000 or total+len(tri)>2400000:
            raise ValueError('合计网格超过 180 万顶点或 240 万三角面，请缩小选择范围')
        if origin is None:
            origin=m[:3,3]+m[:3,:3]@np.asarray(me.vertices[0].co)
        scale=ref.T@m[:3,:3]
        off=ref.T@(m[:3,3]-origin)
        co=(ms.read(me.vertices,'co',3,np.float32)@scale.T+off).astype(np.float32)
        if not np.isfinite(co).all():raise ValueError('存在非有限坐标')
        tr=ms.read(tri,'vertices',3,np.int32)
        f=ms.read(tri,'material_index',1,np.int32)
        loops=ms.read(tri,'loops',3,np.int32)
        mslots=list(ob.material_slots) or [None]
        f=np.clip(f,0,len(mslots)-1)
        active=len(slots)
        # Material indices are per object. Even equal UV names may refer to different layers.
        uv=np.zeros((len(tri),3,2),np.float32)
        cache={}
        for j,slot in enumerate(mslots):
            role,tex,alpha,col=ms.mat_info(ob,slot)
            if (ob,j) in roles:role=roles[ob,j]
            elif slot and slot.material and not convert.managed(slot.material) and detect:
                mat=bank.origin(slot.material)
                role=detect.predict(ob,j,mat,convert.inspect(mat)[0],role)[0]
            if tex:
                img,channel=tex
                layer=me.uv_layers.get(channel)if channel else me.uv_layers.active
                if layer and len(layer.uv)==len(me.loops):
                    if layer.name not in cache:
                        cache[layer.name]=np.nan_to_num(ms.read(layer.uv,'vector',2,np.float32))
                    take=f==j
                    uv[take]=cache[layer.name][loops[take]]
                    tex=(img,'merged')
                else:tex=None
            slots.append((role,tex,alpha,col))
        known,w=ms.skeleton(ob) if rest else ({},None)
        if known and not sk:
            for key,value in known.items():
                def trx(v):return None if v is None else (scale@v+off).astype(np.float32)
                sk[key]=[trx(v)for v in value]if isinstance(value,list)else trx(value)
        if w is not None:mapped=True
        weights.append(w if w is not None else np.zeros((len(co),len(ms.GROUPS)),np.float32))
        for key,seq in region_ids(ob,me,offset,mslots,f,tr).items():regions[key].extend(seq)
        geom.append((co,tr+offset,f+active,uv.reshape(-1,2)))
        pieces.append((ob.name,len(co),len(tr)))
        offset+=len(co);total+=len(tr);corner+=len(tr)*3
    if not total:raise ValueError('可见网格没有三角面')
    v,ind,mi,uv=(np.concatenate(q)for q in zip(*geom))
    loops=np.arange(corner,dtype=np.int32).reshape(-1,3)
    uvmap={'merged':uv}
    role=np.asarray([k[0] for k in slots])[mi]
    live=np.asarray([k[2]>.075 for k in slots])[mi]
    visible=live&~np.isin(role,['SHADOW','FOG','EXPRESSION'])
    if not visible.any():raise ValueError('所有部件均为隐藏表面')
    used=np.unique(ind[visible]);pts=v[used]
    lo=pts.min(0);hi=pts.max(0);d=hi-lo
    extent=float(max(d))
    if extent<1.e-7:raise ValueError('模型尺寸无效')
    head=sk.get('head')
    hasface=any(k[0]=='FACE' for k in slots)
    hasdetail=any(k[0] in {'HAIR','EYE','SCLERA'}for k in slots)
    fraction=float((head[2]-lo[2])/max(d[2],1.e-8)) if head is not None else None
    fits=head is None or .66<fraction<.984
    # A skinned suit, helmet or animal can have a bone called Head but no face.
    # It must not sprout stylised human eyes on a visor.
    human=bool(fits and hasface and hasdetail and d[2]>1.04*max(d[0],d[1]))
    if mode=='SHAPE':human=False
    if mode=='HUMAN':human=True
    if human:
        try:
            src=ms.fit(v,ind,loops,mi,sk,np.concatenate(weights)if mapped else None,slots,
                   shared_uv=uvmap,allow_stub=mode=='HUMAN')
        except ValueError:
            if mode=='HUMAN':raise
            human=False
    if not human:
        src=dict(v=v,ind=ind,loops=loops,mi=mi,slots=slots,live=live,visible=visible,
                 raw_count=total,mid=(lo+hi)/2,uv=uvmap,H=extent,base=float(lo[2]),apex=float(hi[2]),
                 eyes=float((lo[2]+hi[2])*.5),unit=extent*.43,rig=bool(assembly.armature(lead)))
    src.update(human=human,region_tags=regions,parts=pieces,rest=rest)
    return src

