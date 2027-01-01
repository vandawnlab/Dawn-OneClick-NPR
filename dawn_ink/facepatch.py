# SPDX-License-Identifier: GPL-3.0-or-later
"""Promote contiguous MMD skin patches that were split into separate materials.
Disconnected mouth geometry, lashes and pasted expressions retain their roles.
"""
from collections import Counter,defaultdict
import numpy as np

def fingerprint(material):
    from . import convert,reflow
    if not material or not material.node_tree:return None
    group,_,why=convert.inspect(material)
    if why or not group or group.type!='GROUP':return None
    a=group.inputs['Alpha']
    if a.is_linked or a.default_value<.965:return None
    if material.surface_render_method!='DITHERED':return None
    ad=material.node_tree.animation_data
    if ad and (ad.action or ad.nla_tracks or any(f.data_path==a.path_from_id('default_value')for f in ad.drivers)):return None
    tex=reflow.base_tex(material)
    if not tex:return None
    col=group.inputs['Diffuse Color']
    if col.is_linked:return None
    return (*tex,tuple(round(float(c),3) for c in col.default_value[:3]))

def values(collection,name,dtype=np.int32,width=1):
    a=np.empty(len(collection)*width,dtype)
    collection.foreach_get(name,a)
    return a if width==1 else a.reshape(-1,width)

def adjacent(me,layer,allowed):
    """Count common mesh edges on both sides of a continuous UV chart."""
    if not me.polygons or not layer or len(layer.uv)!=len(me.loops):return Counter()
    total=values(me.polygons,'loop_total')
    slot=np.repeat(values(me.polygons,'material_index'),total)
    ix=np.flatnonzero(np.isin(slot,list(allowed)))
    if len(ix)<6:return Counter()
    edge=values(me.loops,'edge_index')
    order=ix[np.argsort(edge[ix],kind='stable')]
    a,b=order[:-1],order[1:]
    m=(edge[a]==edge[b])&(slot[a]!=slot[b])
    a,b=a[m],b[m]
    nxt=np.arange(len(edge),dtype=np.int32)+1
    ends=total.cumsum()-1
    nxt[ends]-=total
    uv=values(layer.uv,'vector',np.float32,2)
    cond=(np.max(np.abs(uv[a]-uv[nxt[b]]),axis=1)<.000025)&(np.max(np.abs(uv[nxt[a]]-uv[b]),axis=1)<.000025)
    pairs=np.sort(np.column_stack([slot[a[cond]],slot[b[cond]]]),axis=1)
    counts=Counter((int(i),int(j))for i,j in pairs)
    # Some PMX exporters duplicate all boundary vertices at a material split.
    # Require opposite winding plus identical positions AND texcoords at both
    # ends. This is a read-only lookup, not a weld of the original geometry.
    free=ix[np.bincount(edge,minlength=len(me.edges))[edge[ix]]==1]
    if 8<=len(free)<=30000:
        v=values(me.loops,'vertex_index')
        co=values(me.vertices,'co',np.float32,3)
        def key(i):
            return (*co[v[i]],*uv[i])
        seen={}
        for i in free:
            u=key(i);v2=key(nxt[i])
            if u==v2:continue
            owner=int(slot[i]);prev=seen.get((v2,u))
            if prev is not None and prev!=owner:
                counts[tuple(sorted((prev,owner)))]+=1
            seen[u,v2]=owner
    return counts

def patch_colors(me,layer,tex,slots):
    """Use the source texels as a second check. Some lash strips share edges."""
    from . import reflow,minisource
    try:buf=reflow.load_pixels(tex)
    except (ValueError,MemoryError,RuntimeError,ReferenceError):return {}
    tri=me.loop_triangles
    owner=values(tri,'material_index')
    loops=values(tri,'loops',np.int32,3)
    uv=values(layer.uv,'vector',np.float32,2)
    colors={}
    for slot in slots:
        ix=loops[owner==slot]
        if len(ix)<4:continue
        points=uv[ix[::max(1,len(ix)//2048)]].mean(1)
        if not np.isfinite(points).all():continue
        samples=minisource.sample(buf,points)
        if np.mean(samples[:,3]>.7)<.80:continue
        samples=samples[samples[:,3]>.7,:3]
        if tex.is_float or tex.colorspace_settings.name not in {'sRGB','sRGB - Texture','Utility - sRGB - Texture'}:
            samples=minisource.srgb(samples)
        colors[slot]=np.quantile(samples,[.25,.5,.75],axis=0)
    return colors

def reconcile(plan):
    if not any(x.role=='FACE'and not x.pinned for x in plan):return plan
    if not any(x.role in {'MOUTH','INK'}and not x.pinned for x in plan):return plan
    index=defaultdict(list)
    for i,item in enumerate(plan):
        if item.pinned or item.sample or item.role not in {'MOUTH','INK','FACE'}:continue
        key=fingerprint(item.src)
        if key:index[(item.obj,key)].append(i)
    resolved=list(plan)
    for (ob,key),items in index.items():
        known={plan[i].idx for i in items if plan[i].role=='FACE'}
        if not known or len(known)==len(items):continue
        layers=ob.data.uv_layers
        if not layers:continue
        tex,uv,albedo=key
        layer=layers.get(uv) if uv else next((x for x in layers if x.active_render),layers.active)
        candidates={plan[i].idx:i for i in items}
        counts=adjacent(ob.data,layer,candidates)
        if not any(n>=4 and ((a in known)!=(b in known)) for (a,b),n in counts.items()):continue
        colors=patch_colors(ob.data,layer,tex,candidates)
        original=set(known)
        # A cheek patch may connect a second patch around the lips to the face.
        for step in range(3):
            current=set()
            for (a,b),n in counts.items():
                if n<4 or (a in known)==(b in known):continue
                candidate=b if a in known else a
                if candidate not in colors:continue
                if any(ref in colors and
                       np.linalg.norm(colors[ref][1]-colors[candidate][1])<.155 and
                       np.max(np.abs(colors[ref]-colors[candidate]))<.235 for ref in original):
                    current.add(candidate)
            if not current:break
            known.update(current)
        for slot in known:
            i=candidates[slot]
            if plan[i].role!='FACE':resolved[i]=plan[i]._replace(role='FACE')
    return resolved
