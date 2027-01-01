# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional bone / morph evidence for unlabelled humanoid material slots."""
import re
import numpy as np
from . import expressions

def group_role(name):
    s=re.split('[:|]',name.casefold())[-1]
    s=re.sub(r'^(?:bip\d+|mixamorig|def|j_bip|j_sec)[_. -]*','',s)
    if re.search(r'まつ[げ毛]|睫|眉|eyebrow|eyelash|brow|eyelid',s):return 'line'
    if re.search(r'(?:^|[_. -]|left|right)(?:eye|iris|eyeball|pupil)(?:$|[_. -]|\d)|^(?:左|右)?(?:目|眼球)(?:$|[. _])',s):return 'iris'
    if re.search(r'髪|髮|头发|发尾|刘海|hair|bangs?|ponytail|pigtail|fringe|braid|ahoge',s):return 'hair'
    if re.search(r'^(?:頭|头|head|首|neck)(?:$|[._ -]|\d)',s):return 'head'
    if re.search(r'帽|hat|cap_|skirt|dress|ribbo[nm]|robe|coat|sleeve|裤|袖|裙|clothing|cape|scarf|cuff|pad[s_]|マフラー',s):return 'wear'
    if re.search(r'尾巴|tail[_. \d]|なびき毛',s):return 'tail'
    if re.search(r'手首|指|thumb|index|pinky|finger|hand|wrist',s):return 'hand'
    if re.search(r'ひざ|足首|つま先|knee|foot|ankle|toe|calf|shin|lowerleg',s):return 'leg'
    if re.search(r'腰|上半身|下半身|腕|肩|ひじ|足|spine|chest|arm|hips|elbow|shoulder|leg|thigh',s):return 'body'
    return ''

KEYS=('head','hair','iris','line','wear','tail','hand','leg','body')
BROW={'RISE','FOCUS','SAD'}
MOUTH={'OPEN','SMILE','ROUND','LAUGH'}
LIDS={'L','R','BLINK','SQUINT','WIDE','CLOSE'}

def read_slots(ob):
    # No retained Blender references. Limit work for dense scans, shape-key libraries
    # and meshes consisting of unrelated object parts.
    from .signals import read
    me=ob.data
    if len(me.vertices)>450000 or len(me.loops)>3000000:return {}
    bones={b.index:KEYS.index(t) for b in ob.vertex_groups if (t:=group_role(b.name))}
    sk=expressions.source(ob)
    if not bones and not sk:return {}
    idx=read(me.loop_triangles,'material_index',1,np.int32)
    tri=read(me.loop_triangles,'vertices',3,np.int32)
    if not len(tri):return {}
    order=np.argsort(idx,kind='stable')
    slots,starts,count=np.unique(idx[order],return_index=True,return_counts=True)
    ids={int(k):np.unique(tri[order[i:i+n:max(1,int(n)//1600)]]) for k,i,n in zip(slots,starts,count)}
    weights=np.zeros((len(me.vertices),len(KEYS)),np.float32)
    if bones:
        for v in me.vertices:
            for g in v.groups:
                j=bones.get(g.group)
                if j is not None and g.weight>.02:weights[v.index,j]+=g.weight
    morph=np.zeros((len(me.vertices),3),bool)
    if sk and len(me.vertices)<=180000:
        base=read(me.vertices,'co',3,np.float32)
        eps=max(1.e-7,float(np.ptp(base,axis=0).max())*.000016)
        seen={}
        for m in list(sk.key_blocks)[1:300]:
            bucket=expressions.bucket(m.name)
            j=0 if bucket in LIDS else 1 if bucket in MOUTH else 2 if bucket in BROW else -1
            if j<0 or seen.get(j,0)>=8 or len(m.data)!=len(me.vertices):continue
            seen[j]=seen.get(j,0)+1
            morph[:,j]|=np.max(np.abs(read(m.data,'co',3,np.float32)-base),axis=1)>eps
    out={}
    for i,v in ids.items():
        if len(v):
            a=dict(zip(KEYS,np.minimum(1.,weights[v]).mean(0)))
            out[i]=(a,*morph[v].mean(0))
    return out

def infer(det,ob,k,n,kind):
    from .signals import image_path,base,socket,ALPHA
    if ob not in det.anatomy:det.anatomy[ob]=read_slots(ob)
    d=det.anatomy[ob].get(k)
    if d is None:return
    a,lid,lip,brow=d
    tri=det.geometry(ob).get(k)
    if not tri:return
    h=det.units[ob]
    lo,hi=det.bounds[h]
    H=max(hi[2]-lo[2],.00001)
    xyz=tri[0]
    w,depth,height=np.ptp(xyz,axis=0)/H
    z=(xyz.mean(0)[2]-lo[2])/H
    face=a['head']>.46
    alpha=socket(n,ALPHA,'VALUE')
    if alpha and not alpha.is_linked and alpha.default_value<.04:
        if a['iris']>.1 or face and max(lid,lip,brow)>.05:return 'EXPRESSION','隐藏表情层'
        return
    if a['iris']>.52:return 'EYE','眼球骨骼权重'
    if a['line']>.4:return 'INK','眉睫骨骼权重'
    if a['hair']>.105 or a['hair']>.042 and face:return 'HAIR','发束骨骼权重'
    if a['wear']>.28:return 'CLOTH','服饰骨骼权重'
    if a['tail']>.4:return 'FUR','尾部骨骼权重'
    if (face or lid>.005 and lip>.005) and lip>.004 and max(lid,brow)>.01 and height>.041 and w>.05:
        return 'FACE','眨眼与口型形变区域重合'
    # Sample UVs only for unresolved regions. Blender returns color textures in
    # scene linear for float buffers and display space for byte images.
    value=None
    t=base(n);tex=image_path(t)
    if tex:
        p=det.sample(ob,k,*tex)
        if p is not None:
            opaque=p[p[:,3]>.23,:3]
            if len(opaque):
                value=np.median(opaque,axis=0)
                if tex[0].is_float:value=np.maximum(0,value)**.4545
    elif t and not t.is_linked:value=np.maximum(0,np.array(t.default_value[:3]))**.4545
    if value is not None:
        r,g,b=value
        if lip>.24 and lid<.05 and (face or height<.04):
            if min(value)>.82 and np.ptp(value)<.09:return 'TEETH','浅色口型形变区域'
            return 'MOUTH','口型形变区域'
        if max(lid,brow)>.08 and lip<.09 and (face or height<.065):
            if min(value)>.63 and np.ptp(value)<.15:return 'SCLERA','眼睑形变和浅色'
            if r+.05<b or min(value)>.49 and np.ptp(value)<.09 and lid>.6:return 'EYE','眼部形变和颜色'
            return 'INK','眉睫形变和深色'
        warm=r>g+.014 and r>.52 and b>.22 and g>=b-.05 and r-g<.38
        if (warm or min(value)>.59 and r>=g-.01) and a['hand']>.17 and a['wear']<.05 and height>.35:
            return 'SKIN','手指与身体权重和肤色'
        if face and z>.64 and warm and .06<height<.23 and .052<w<.24 and max(lid,lip)>.01:
            return 'FACE','头骨、肤色和局部形变'
    if a['leg']>.68 and z<.18 and height<.24:return 'CLOTH','足踝范围'
    if kind=='MMD' and a['body']+a['leg']>.55 and a['hand']<.025 and z<.78 and height>.1:
        return 'CLOTH','躯干及服装范围'
    return None
