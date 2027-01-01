# SPDX-License-Identifier: GPL-3.0-or-later
"""Identify separate hair pieces only within one selected rig and head."""
from mathutils import Vector

def owner(ob):
    return ob.find_armature() or ob.parent

def independent(src,dst):
    # Only use stacks that cannot reference the receiving face. User geometry
    # nodes, deform-by-surface and parent/constraint chains are never guessed.
    from . import normals,overlays,outline
    if src==dst or src.hide_render or src.hide_viewport:return False
    if src.constraints or src.parent==dst:return False
    own=[normals.modifier(src),overlays.mod_for(src),outline.modifier(src)]
    for mod in src.modifiers:
        if mod in own:continue
        if mod.type not in {'ARMATURE','SUBSURF','SMOOTH','CORRECTIVE_SMOOTH','WEIGHTED_NORMAL',
                            'SOLIDIFY','EDGE_SPLIT','DECIMATE','TRIANGULATE','WELD','BEVEL'}:return False
    for block in (src,src.data,src.data.shape_keys):
        if not block or not block.animation_data:continue
        for curve in block.animation_data.drivers:
            if any(t.id==dst for v in curve.driver.variables for t in v.targets):
                return False
    return True

def find(ob,face,by_object,s,for_crown=False):
    if not for_crown and (not (s.bangs and s.bangs_rig) or s.bangs_object or s.bangs_group.strip()):return ()
    key=owner(ob)
    if not key:return ()
    # A multi-head rig requires explicit selection. Proximity alone cannot
    # establish ownership when two characters stand close to one another.
    related=[(a,b) for a,b in by_object.items() if a!=ob and owner(a)==key]
    if not related or any('FACE' in role.values() for obj,role in related):return ()
    from .headframe import FRONTS
    fwd=Vector(FRONTS[s.sdf_front])
    right=Vector((0.,0.,1.)).cross(fwd)
    def coords(q):return (q.dot(right),q.z,q.dot(fwd))
    center=[coords(p.center) for p in ob.data.polygons if p.material_index==face]
    if not center:return ()
    xlo,ylo,zlo=map(min,zip(*center))
    xhi,yhi,zhi=map(max,zip(*center))
    width=xhi-xlo
    height=yhi-ylo
    if min(width,height)<1e-6:return ()
    result=[]
    for src,roles in related:
        ids={i for i,r in roles.items() if r=='HAIR'}
        if not ids or not independent(src,ob):continue
        mat=ob.matrix_world.inverted_safe()@src.matrix_world
        used=set()
        for p in src.data.polygons:
            if p.material_index not in ids or p.material_index in used:continue
            x,y,z=coords(mat@p.center)
            if (xlo-.18*width<x<xhi+.18*width and ylo+.16*height<y<yhi+.33*height
                    and zhi-.68*width<z<zhi+.57*width):
                used.add(p.material_index)
            if used==ids:break
        if used:result.append((src,tuple(sorted(used))))
    return tuple(sorted(result,key=lambda entry:entry[0].name_full))
