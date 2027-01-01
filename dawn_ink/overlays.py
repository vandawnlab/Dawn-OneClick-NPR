# SPDX-License-Identifier: GPL-3.0-or-later
"""Separate exact MMD expression and clothing layers on evaluated geometry only."""
from collections import defaultdict
import bpy
from . import convert
from .shaders import new

MARK='_di_mmd_layer'
NAME='Dawn Ink · MMD 重合层分离'

def mod_for(ob):
    return next((m for m in ob.modifiers if m.type=='NODES' and m.node_group and m.node_group.get(MARK)=='DawnInk.1'),None)

def find(items):
    # MMD exports both coincident expression decals and independently indexed
    # backface sheets. Coordinates must match exactly, never by proximity.
    import re
    ob=items[0].obj
    if any(m.type not in {'ARMATURE','NORMAL_EDIT','WEIGHTED_NORMAL','DATA_TRANSFER'}
           and m!=mod_for(ob) and not (m.type=='NODES' and m.node_group and
                     m.node_group.get('_dawn_ink_normals_2')=='DI.2') for m in ob.modifiers):
        return []
    active,hidden,extra=set(),set(),set()
    garments={'CLOTH','LEATHER','LACE','STOCKING','SILK','FUR','METAL','ACCESSORY'}
    roles,names={},{}
    for it in items:
        if not it.src:continue
        node=convert.inspect(it.src)[0]
        if not node or node.type!='GROUP' or not node.node_tree or node.node_tree.name.split('.')[0]!='MMDShaderDev':
            continue
        alpha=node.inputs.get('Alpha')
        if not alpha or alpha.is_linked:continue
        name=re.sub(r'\.\d{3,}$','',it.src.name).rstrip().replace('＋','+').replace('內','内')
        names[it.idx]=name
        roles[it.idx]=getattr(it,'role',None)
        if alpha.default_value<=.00001:
            hidden.add(it.idx)
        elif alpha.default_value>=.99999:
            (extra if name.endswith('+') else active).add(it.idx)
    if not active:return []
    # A named inner or '+' sheet may have a few non-duplicated seams. Only
    # consider a unique counterpart of the same role. Partial transparency
    # can be intentional, so never replace Alpha or the texture inputs.
    named={}
    for k,name in names.items():
        if k in hidden or roles[k] not in garments:continue
        paired=(name[:-1] if name.endswith('+') else name.replace('内','外') if '内' in name else '')
        if not paired:continue
        match=[j for j in active if j!=k and names[j]==paired and roles[j]==roles[k]]
        if len(match)==1:named[k]=match[0]
    skin={k for k in active if roles[k]=='SKIN'}
    outer={k for k in active if roles[k] in {'CLOTH','LEATHER','SILK','LACE','STOCKING'}}
    if not (hidden or extra or named or (skin and outer)):return []
    # Keep exact expression matching based on the shared original indices.
    # The geometry is only separated inside the evaluated modifier.
    coords=[v.co[:] for v in ob.data.vertices]
    faces=defaultdict(set)
    covers=set()
    repeated=set()
    compare=set(named)|set(named.values())
    if skin and outer:compare.update(skin|outer)
    shapes=defaultdict(dict)
    ambiguous=defaultdict(set)
    for poly in ob.data.polygons:
        i=poly.material_index
        if i not in active and i not in hidden and i not in extra and i not in compare:continue
        verts=tuple(sorted(poly.vertices))
        key=tuple(sorted(coords[j] for j in verts)) if i not in hidden and (extra or i in compare) else None
        if i in active:
            if hidden:covers.add(verts)
            if key is not None and extra:
                if key in covers:repeated.add(key)
                covers.add(key)
        elif i in extra or i in hidden:
            faces[i].add(verts if i in hidden else key)
        if key is not None and i in compare:
            if key in shapes[i]:ambiguous[i].add(key)
            else:shapes[i][key]=poly.normal.copy()
    covers.difference_update(repeated)
    move={i for i,group in faces.items() if group and group.issubset(covers)}
    for i,j in named.items():
        if i in move:continue
        # Exact topology and opposite face directions on at least 90% of
        # the lining are required. Move the connected sheet as a unit so
        # there is no slit at the unmatched hem.
        a,b=shapes[i],shapes[j]
        if len(a)<24:continue
        keys=(a.keys() & b.keys())-ambiguous[i]-ambiguous[j]
        if len(keys)*10<9*len(a):continue
        rev=sum(a[k].dot(b[k])<-.999 for k in keys)
        if rev*10>=9*len(a):move.add(i)
    if skin and outer:
        # A separate fabric print may cover precisely the same polygons as
        # a skin slot. Never infer this from names or a partial overlap.
        for i in outer:
            a=shapes[i]
            if len(a)<24 or ambiguous[i] or i in move:continue
            refs=[j for j in skin if a.keys()<=shapes[j].keys() and not a.keys()&ambiguous[j]]
            if len(refs)==1 and all(n.dot(shapes[refs[0]][k])>.999 for k,n in a.items()):
                move.add(i)
    return sorted(move)

def build(ob,indices):
    tree=bpy.data.node_groups.new(NAME,'GeometryNodeTree')
    try:
        tree[MARK]='DawnInk.1'
        tree['_di_offset_slots']=' '.join(str(i) for i in indices)
        tree.is_modifier=True
        tree.interface.new_socket(name='几何',in_out='INPUT',socket_type='NodeSocketGeometry')
        tree.interface.new_socket(name='几何',in_out='OUTPUT',socket_type='NodeSocketGeometry')
        n=lambda typ,x,y,title='':new(tree,typ,x,y,title)
        link=tree.links.new
        src=n('NodeGroupInput',-850,390)
        idx=n('GeometryNodeInputMaterialIndex',-890,110)
        size=max(max(v[d] for v in ob.bound_box)-min(v[d] for v in ob.bound_box) for d in range(3))
        offset=max(.000001,size*.00016)
        select=None
        for j,i in enumerate(indices):
            cmp=n('ShaderNodeMath',-660,160-215*j,'重合层 '+str(i))
            cmp.operation='COMPARE'
            link(idx.outputs[0],cmp.inputs[0])
            cmp.inputs[1].default_value=i
            cmp.inputs[2].default_value=.01
            if select is None:
                select=cmp.outputs[0]
            else:
                gate=n('FunctionNodeBooleanMath',-455,160-180*j)
                gate.operation='OR'
                link(cmp.outputs[0],gate.inputs[0])
                link(select,gate.inputs[1])
                select=gate.outputs[0]
        sep=n('GeometryNodeSeparateGeometry',-215,380,'分开重合面')
        sep.domain='FACE'
        link(src.outputs[0],sep.inputs['Geometry'])
        link(select,sep.inputs['Selection'])
        norm=n('GeometryNodeInputNormal',-205,60)
        scale=n('ShaderNodeVectorMath',0,60,'沿法线偏移')
        scale.operation='SCALE'
        link(norm.outputs[0],scale.inputs[0])
        scale.inputs['Scale'].default_value=offset
        pos=n('GeometryNodeSetPosition',215,260)
        link(sep.outputs['Selection'],pos.inputs['Geometry'])
        link(scale.outputs[0],pos.inputs['Offset'])
        join=n('GeometryNodeJoinGeometry',440,460)
        link(sep.outputs['Inverted'],join.inputs[0])
        link(pos.outputs[0],join.inputs[0])
        from . import speed
        draft=speed.overlay(tree,src.outputs[0],select,scale.outputs[0])
        geo=speed.choose(tree,join.outputs[0],draft,1220,265)
        end=n('NodeGroupOutput',1290,455)
        link(geo,end.inputs[0])
        return tree
    except Exception:
        bpy.data.node_groups.remove(tree)
        raise

def add(plan):
    by_obj=defaultdict(list)
    for i in plan:
        by_obj[i.obj].append(i)
    added=[]
    try:
        for ob,items in by_obj.items():
            old=mod_for(ob)
            indices=find(items)
            if indices:
                tree=build(ob,indices)
                mod=old or ob.modifiers.new(NAME,'NODES')
                added.append((ob,mod,old.node_group if old else None))
                mod.node_group=tree
                mod.show_expanded=False
    except Exception:
        from . import outline
        outline.rollback(added)
        raise
    return added

def clear(objects):
    for ob in objects:
        mod=mod_for(ob)
        if mod:
            ob.modifiers.remove(mod)
