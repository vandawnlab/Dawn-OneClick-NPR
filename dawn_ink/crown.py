# SPDX-License-Identifier: GPL-3.0-or-later
"""A head frame carried by a separate, rigged hair mesh.

Find a single plausible head on the same rig. Transfer fitted rest coordinates
as numbers, then reconstruct in hair space from three non-collinear vertices.
The face can raycast onto the hair. No reverse object link is added.
"""
import math,json
from mathutils import Vector
from . import autohair,headframe
TAG='_di_fitted_crown'

def frame_from(head,face,hair,slots,s):
    from . import outline,overlays,normals,rehearsal
    if not autohair.independent(hair,head):return
    own=(outline.modifier(hair),overlays.mod_for(hair),normals.modifier(hair))
    if any((m.show_viewport or m.show_render) and m not in own and m.type not in
           {'ARMATURE','WEIGHTED_NORMAL','SMOOTH','CORRECTIVE_SMOOTH','NORMAL_EDIT'} for m in hair.modifiers):return
    try:transform=hair.matrix_world.inverted()@head.matrix_world
    except ValueError:return
    m=transform.to_3x3()
    scale=max(a.length for a in m.col)
    if min(a.length for a in m.col)<1.e-6 or m.determinant()<.9998*scale**3:return
    # Use the same face-centre convention as GeometryNodeAttributeStatistic.
    f=m@Vector(headframe.FRONTS[s.sdf_front]);f.normalize()
    u=m@Vector((0,0,1));u.normalize()
    r=u.cross(f).normalized()
    def loc(point):return Vector((point.dot(r),point.dot(u),point.dot(f)))
    coords=[loc(transform@p.center) for p in head.data.polygons if p.material_index==face]
    if not coords:return
    lo=Vector(tuple(map(min,zip(*coords))));hi=Vector(tuple(map(max,zip(*coords))))
    span=hi-lo;width,height,depth=span
    if min(width,height,depth)<1.e-6:return
    vertices=hair.data.vertices
    candidates={j for p in hair.data.polygons if p.material_index in slots for j in p.vertices}
    weights={g.index for g in hair.vertex_groups if g.name.lower() in {a.lower()for a in rehearsal.BONES['head']}}
    def score(ix):
        v=vertices[ix]
        if weights and not any(g.group in weights and g.weight>=.87 for g in v.groups):return
        q=loc(v.co)-lo
        x=q.x/width-.5;z=q.y/height;y=(q.z-depth)/width+.52
        if not (.42<z<1.32 and abs(x)<.81 and .12<math.hypot(x,y)<1.08):return
        return (x,z,y)
    pts=[(j,score(j))for j in sorted(candidates)]
    pts=[(j,p) for j,p in pts if p is not None]
    if len(pts)<6:return
    def closest(x,z,y):
        return min(pts,key=lambda k:sum((a-b)**2 for a,b in zip(k[1],(x,z,y))))[0]
    ids=(closest(-.44,.71,.14),closest(.44,.71,.14),closest(0.,1.08,.36))
    a,b,c=[vertices[i].co.copy() for i in ids]
    side=b-a
    if side.length<width*.26:return
    side.normalize()
    plane=side.cross(c-a)
    if plane.length<height*.14:return
    plane.normalize()
    vertical=plane.cross(side)
    def coef(v):return tuple(float(v.dot(t)) for t in (side,plane,vertical))
    return dict(count=len(vertices),ids=ids,r=coef(r),f=coef(f),slots=tuple(slots),
                basis=[tuple(r),tuple(f),tuple(u)],origin=tuple(a),
                low=tuple(lo-loc(a)),span=tuple(span),front=s.sdf_front)

def partners(groups,s):
    if not s.hair_v2 or not s.mmd_face or len(groups)<2:return {}
    heads=[a for a,roles in groups.items() if 'FACE'in roles.values()]
    hair=[a for a,roles in groups.items() if 'HAIR'in roles.values()]
    if not heads or not hair:return {}
    keys={autohair.owner(ob)for ob in heads}&{autohair.owner(ob)for ob in hair}
    keys.discard(None)
    if not keys:return {}
    used={}
    for ob,allslots in groups.items():
        if autohair.owner(ob) not in keys:continue
        indices={p.material_index for p in ob.data.polygons}
        used[ob]={j:r for j,r in allslots.items() if j in indices}
    out={}
    for head,roles in used.items():
        choices={i:0 for i,r in roles.items() if r=='FACE'}
        if not choices:continue
        for p in head.data.polygons:
            if p.material_index in choices:choices[p.material_index]+=1
        main=max(choices,key=choices.get)
        for item,slots in autohair.find(head,main,used,s,for_crown=True):
            fitted=frame_from(head,main,item,slots,s)
            if fitted:out[item]=fitted
    return out

def previous(ob,g,s):
    if not g or not g.get(TAG):return
    data=json.loads(g[TAG])
    if data['front']!=s.sdf_front or data['count']!=len(ob.data.vertices):return
    if any(idx<0 or idx>=len(ob.data.vertices)for idx in data['ids']):return
    return data
