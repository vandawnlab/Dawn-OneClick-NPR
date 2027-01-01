# SPDX-License-Identifier: GPL-3.0-or-later
"""Derive a few fixed descriptive flags from the visible parts of a rest mesh."""
import re
import unicodedata
import numpy as np
from . import bank,aiplan

RULES=tuple((k,re.compile(pattern)) for k,pattern in (
    ('GLASSES',r'眼鏡|眼镜|メガネ|めがね|(?:^|[_. -])(?:eyewear|spectacles|eyeglasses|glasses|glass[_. -]?(?:jnt|frame))(?:$|[_. 0-9-])'),
    ('TAIL',r'^(?:[左右后後]?[獸兽狐狼猫貓龍龙]?尾(?:巴)?|しっぽ|尻尾|(?:dragon[_. -]?)?tail)(?:$|[_. 親亲骨根0-9-])'),
    ('HORNS',r'^(?:[左右]?[獸兽龍龙鬼牛]?角|horns?)(?:$|[_. 0-9-])'),
    ('EARS',r'^(?:[左右]?[獣兽兔狐猫貓]?耳|(?:bunny|fox|cat)?ears?)(?:$|[_. 親亲根0-9-])'),
    ('HALO',r'光[环環]|天使の輪|(?:^|[_. -])halo(?:$|[_. 0-9-])'),
    ('WINGS',r'^(?:[左右]?(?:翼|翅膀|羽翼)|wings?)(?:$|[_. 親亲根0-9-])'),
    ('HAT',r'帽子|礼帽|禮帽|ベレー|(?:^|[_. -])(?:hat|beret|cap)(?:$|[_. 0-9-])'),
    ('BRAID',r'[辫辮]子|三つ編み|braid'),
    ('SCARF',r'围巾|圍巾|マフラー|scarf'),
    ('PONY',r'馬尾|马尾|ponytail|ポニーテール'),
    ('HAIRPIN',r'(?:头饰|頭飾|发饰|髮飾|髪飾|髪留|发夹|髮夾|发环|髮環|hairpin|hairclip)'),
    ('BACKBOW',r'[後后]腰[結结]|back[_. -]?bow'),
    ('FLY',r'披肩|肩披|披风|披風|shawl|mantle|cloak'),
    ('FAN',r'^(?:[左右]?扇[子面]?|fan)(?:$|[_. 0-9-])'),
    ('DRAPE',r'^(?:[左右]?袖[子口]?|sleeve|arm[_. -]?ribbon|wrist[_. -]?drape)(?:$|[_. +0-9-])')))

def tags(name):
    key=unicodedata.normalize('NFKC',name[:160]).casefold()
    return tuple(k for k,pat in RULES if pat.search(key))

def regions(ob,src):
    """Use weighted visible vertices; e.g. an unused wardrobe bone is not a cue.
    Measurements are in the character's own head-width unit. Nothing is saved on the mesh.
    """
    ids=src['ind'];mi=src['mi']
    roles=np.asarray([s[0] for s in src['slots']])
    active=src['live']&~np.isin(roles[mi],('TRANSPARENT','FOG','SHADOW','EXPRESSION'))
    used=np.zeros(len(src['v']),bool)
    used[ids[active].ravel()]=True
    groups={}
    if 'region_tags' in src:
        for tag,arrays in src['region_tags'].items():
            for indices in arrays:
                relevant=indices[used[indices]]
                if len(relevant)>2:groups.setdefault(tag,[]).append(relevant)
        return groups
    for i,slot in enumerate(ob.material_slots):
        m=bank.origin(slot.material)
        matches=tags(m.name) if m else ()
        if not matches:continue
        ii=np.unique(ids[active&(mi==i)])
        if len(ii)>2:
            for tag in matches:groups.setdefault(tag,[]).append(ii)
    bones={g.index:keys for g in ob.vertex_groups if (keys:=tags(g.name))}
    if bones:
        extra={}
        for v in ob.data.vertices:
            if not used[v.index]:continue
            for g in v.groups:
                if g.weight<.10 or g.group not in bones:continue
                for tag in bones[g.group]:extra.setdefault(tag,[]).append(v.index)
        for tag,ix in extra.items():
            if len(ix)>2:groups.setdefault(tag,[]).append(np.asarray(ix,dtype=np.int32))
    return groups

def detect(ob,src):
    groups=regions(ob,src)
    seen=set()
    for tag,arrays in groups.items():
        ix=np.unique(np.concatenate(arrays))
        v=src['v'][ix].astype(np.float32)
        v[:,:2]-=src['mid'][:2];v[:,2]-=src['eyes']
        x,y,z=(v/src['unit']).T
        if tag=='GLASSES' and np.count_nonzero((np.abs(z)<.28)&(np.abs(x)<.91)&(y<.12))<3:continue
        if tag=='EARS' and z.max()<1.08:continue
        if tag in ('HORNS','HAT','HALO') and z.max()<.38:continue
        if tag in ('BRAID','PONY','HAIRPIN') and z.max()<-.75:continue
        if tag=='TAIL' and (np.ptp(z)<1.25 and np.ptp(y)<1.25 or np.median(z)>-.92):continue
        if tag=='DRAPE':
            # In a frontal orthographic view -X is screen left. Require an
            # asymmetric, extended silhouette away from the torso and below a cuff.
            lengths=[]
            for sign in (-1,1):
                q=(x*sign>1.06)&(z<-.9)
                lengths.append(float(np.percentile(-z[q],95)) if q.sum()>=12 else 0.)
            if max(lengths)>4.2 and abs(lengths[0]-lengths[1])>1.10:
                seen.add('SLEEVE_L' if lengths[0]>lengths[1] else 'SLEEVE_R')
            continue
        seen.add(tag)
    return [k for k in aiplan.TRAITS if k in seen][:10]

def tail_points(ob,src=None):
    """Gather a rest-space tail only on unambiguous tagged meshes."""
    if ob is None or ob.type!='MESH':return None
    from . import minisource as ms
    if src is None:
        if not any('TAIL' in tags(g.name) for g in ob.vertex_groups):
            if not any(m and 'TAIL' in tags(m.name)for m in (bank.origin(sl.material)for sl in ob.material_slots)):return None
        try:src=ms.data(ob)
        except (ValueError,RuntimeError,ReferenceError):return None
    elif not src['human']:return None
    masks=regions(ob,src).get('TAIL')
    if not masks:return None
    idx=np.unique(np.concatenate(masks))
    pts=src['v'][idx].astype(np.float32)
    pts[:,:2]-=src['mid'][:2]
    pts[:,2]-=src['base']
    points=pts/src['H']
    from . import trailfit
    curve=trailfit.spine(points)
    if curve is None:return None
    # Prefer the actual sampled rest surface to a centred spine approximation.
    # Skip giant or non-textured sources instead of guessing their detail.
    hits=np.zeros(len(src['v']),bool);hits[idx]=True
    use=src['visible']&hits[src['ind']].all(1)
    if not 8<=np.count_nonzero(use)<=64000:return curve
    from . import reflow
    samples=[];texels=[]
    for slot in np.unique(src['mi'][use]):
        key=src['slots'][slot][1]
        if not key:continue
        image,uv=key
        channel=src['uv'].get(uv)
        if channel is None:continue
        try:buf=reflow.load_pixels(image)
        except (ValueError,RuntimeError,MemoryError,ReferenceError):continue
        encoded=(not image.is_float and image.colorspace_settings.name in {'sRGB','sRGB - Texture','Utility - sRGB - Texture'})
        rows=use&(src['mi']==slot)
        tri=src['v'][src['ind'][rows]].copy()
        tri[:,:,:2]-=src['mid'][:2];tri[:,:,2]-=src['base'];tri/=src['H']
        uv=channel[src['loops'][rows]]
        lengths=np.linalg.norm(tri-np.roll(tri,1,axis=1),axis=2).max(1)
        resolution=np.ceil(lengths*176).clip(1,32).astype(int)
        if np.sum((resolution+1)*(resolution+2)//2)>650000:return curve
        for step in np.unique(resolution):
            i,j=np.triu_indices(int(step)+1)
            mix=np.column_stack((i,j-i,step-j)).astype(np.float32)/step
            where=resolution==step
            pos=(mix@tri[where]).reshape(-1,3)
            st=(mix@uv[where]).reshape(-1,2)
            val=ms.sample(buf,st)
            valid=val[:,3]>.25
            samples.append(pos[valid])
            c=val[valid,:3]
            texels.append(c if encoded else ms.srgb(c))
    if not samples or sum(len(x) for x in samples)<80:return curve
    return curve,np.vstack(samples),np.vstack(texels)
