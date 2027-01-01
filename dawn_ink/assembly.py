# SPDX-License-Identifier: GPL-3.0-or-later
"""Resolve one visible asset without joining data, changing selection or evaluating rigs."""
from collections import defaultdict
from mathutils import Vector
def ancestors(ob):
    a=[]
    node=ob.parent
    while node is not None:
        a.append(node)
        node=node.parent
    return a

def product(ob):
    for node in (ob,*ancestors(ob)):
        if node.get('_di_grid_part') or node.get('_di_voxel') or node.get('_di_outline_object'):
            return True
        if getattr(node,'mmd_type','NONE') in {'RIGID_BODY','JOINT','RIGID_GRP_OBJ','JOINT_GRP_OBJ'}:return True
    return False

def candidate(o):
    return (o and o.type=='MESH' and not o.hide_render and not o.hide_viewport
        and o.display_type not in {'BOUNDS','WIRE'} and len(o.data.polygons)>0
        and not o.get('_di_grid_part') and not product(o))

def armature(o):
    if o.type=='ARMATURE':return o
    return o.find_armature() or next((p for p in ancestors(o) if p.type=='ARMATURE'),None)

def anchor(o):
    rig=armature(o)
    if rig:return rig
    if o.type=='EMPTY':return o
    if o.parent and o.parent.type=='EMPTY':return o.parent
    if o.parent and o.parent.type=='MESH':
        a=ancestors(o)
        return next((p for p in a if p.type=='EMPTY'),a[-1])
    return o

class Index:
    """One index per operation. Never keep RNA objects across file loads or undo."""
    def __init__(self,C):
        self.by=defaultdict(list)
        self.below=defaultdict(list)
        self.rigs=defaultdict(set)
        self.items=set()
        for ob in C.visible_objects:
            if not candidate(ob):continue
            self.items.add(ob)
            root=anchor(ob)
            self.by[root].append(ob)
            for a in ancestors(ob):
                if a.type=='EMPTY':
                    self.below[a].append(ob)
                    if root.type=='ARMATURE':self.rigs[a].add(root)
    def relatives(self,ob):
        if ob.type=='EMPTY':
            if len(self.rigs[ob])>1:
                return []
            candidates=self.below[ob]
            return candidates or self.by.get(ob,[])
        return self.by.get(anchor(ob),[])
    def resolve(self,ob,auto):
        if not ob or ob.type not in {'ARMATURE','MESH','EMPTY'}:return []
        if product(ob):return []
        if ob.type=='MESH':
            if ob not in self.items:return []
            if not auto:return [ob]
        return self.relatives(ob)

def scan(C,chosen=None):
    """The selected scope accepts a rig or group root. Slot and visible scopes stay literal."""
    chosen=list(C.selected_objects if chosen is None else chosen)
    if not C.scene.dawn_ink.auto_parts:return chosen
    cache=Index(C)
    result=[]
    for ob in chosen:
        if ob.type=='MESH':result.append(ob)
        related=cache.resolve(ob,True)
        result.extend(related)
        if not related and ob.type!='MESH':result.append(ob)
    return list(dict.fromkeys(result))

def group(C,seed=None):
    """A pixel model represents exactly one subject. Never infer relatedness from proximity."""
    cache=Index(C)
    cfg=C.scene.dawn_ink
    active=seed or C.active_object
    if active is None or product(active):
        raise ValueError('请选择原始网格、骨架或部件的共同父级')
    chosen=[x for x in C.selected_objects if x.type in {'MESH','ARMATURE','EMPTY'} and not product(x)]
    if active not in chosen:chosen=[active]
    if active.type=='EMPTY' and len(cache.rigs[active])>1:
        raise ValueError('此父级下有多个骨架，请单独选择一个角色')
    trial=cache.resolve(active,cfg.auto_parts)
    if not trial:raise ValueError('没有可见的可渲染网格，请检查隐藏状态和选择范围')
    selected=[ob for ob in chosen if ob in cache.items]
    roots=[ob for ob in chosen if ob.type in {'EMPTY','ARMATURE'}]
    if active.type=='MESH':
        # Independent loose meshes only join by explicit multi-selection.
        trial=list(trial)+selected
    if active.type!='MESH' and not cfg.auto_parts:
        trial=list(trial)
    parts=set(trial)
    rigs={armature(o) for o in parts}|{r for r in roots if r.type=='ARMATURE'}
    rigs.discard(None)
    if len(rigs)>1:raise ValueError('选中了多个骨架，请每次生成一个角色')
    if len(parts)>2048:raise ValueError('部件超过 2048 个，请缩小处理范围')
    # Avoid accidentally including selected scenery as an attachment to a rig.
    if rigs and cfg.auto_parts and any(armature(o) for o in parts) and active.type=='MESH':
        rig=next(iter(rigs))
        base=rig.parent
        parts={o for o in parts if armature(o)==rig or (o in selected and (o.parent==base and base is not None))}
    if not parts:raise ValueError('未找到属于所选骨架的网格')
    return sorted(parts,key=lambda o:(-len(o.data.vertices),o.name))

def bounds(parts):
    a=[o.matrix_world@Vector(point)for o in parts for point in o.bound_box]
    low=Vector(min(p[j]for p in a)for j in range(3))
    hi=Vector(max(p[j]for p in a)for j in range(3))
    return low,hi

def fingerprint(parts):
    import hashlib
    rows=sorted((o.name,o.session_uid,len(o.data.vertices),len(o.data.polygons),
        tuple(tuple(round(float(x),7)for x in row) for row in o.matrix_world),
        tuple(s.material.session_uid if s.material else 0 for s in o.material_slots))for o in parts)
    return hashlib.sha256(repr(rows).encode()).hexdigest()
