# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional mesh shell. A marked modifier, no changes to base mesh or slots."""
import bpy
from array import array
from . import convert
from .shaders import new

MARK = '_di_shell_v1'
NAME = 'Dawn Ink · 外描边'

def modifier(ob):
    return next((m for m in ob.modifiers if m.type=='NODES' and m.node_group
                 and m.node_group.get(MARK)=='DawnInk.1'),None)

def build(s):
    mat = bpy.data.materials.new('DI · 轮廓墨色')
    group = None
    try:
        t=mat.node_tree
        t.nodes.clear()
        mat.diffuse_color=(*s.ink_color,1.)
        mat.use_backface_culling = True
        geo=new(t,'ShaderNodeNewGeometry',-800,500)
        paths=new(t,'ShaderNodeLightPath',-800,0)
        front=new(t,'ShaderNodeMath',-550,450,'外壳正面')
        front.operation='SUBTRACT'
        front.inputs[0].default_value=1.
        t.links.new(geo.outputs['Backfacing'],front.inputs[1])
        fac=new(t,'ShaderNodeMath',-340,460,'仅主射线')
        fac.operation='MULTIPLY'
        t.links.new(front.outputs[0],fac.inputs[0])
        t.links.new(paths.outputs['Is Camera Ray'],fac.inputs[1])
        blank=new(t,'ShaderNodeBsdfTransparent',-320,200)
        emi=new(t,'ShaderNodeEmission',-320,0)
        emi.inputs[0].default_value=(*s.ink_color,1.)
        mix=new(t,'ShaderNodeMixShader',-80,330,'剔除背面')
        t.links.new(fac.outputs[0],mix.inputs[0])
        t.links.new(blank.outputs[0],mix.inputs[1])
        t.links.new(emi.outputs[0],mix.inputs[2])
        out=new(t,'ShaderNodeOutputMaterial',140,330)
        t.links.new(mix.outputs[0],out.inputs[0])
        group=bpy.data.node_groups.new(NAME,'GeometryNodeTree')
        group[MARK]='DawnInk.1'
        group.is_modifier=True
        group.interface.new_socket(name='几何',in_out='INPUT',socket_type='NodeSocketGeometry')
        group.interface.new_socket(name='几何',in_out='OUTPUT',socket_type='NodeSocketGeometry')
        n=lambda name,x,y,label='':new(group,name,x,y,label)
        link=group.links.new
        src=n('NodeGroupInput',-840,250)
        normal=n('GeometryNodeInputNormal',-840,-80)
        scale=n('ShaderNodeVectorMath',-590,-60,'沿法线外扩')
        scale.operation='SCALE'
        link(normal.outputs[0],scale.inputs[0])
        scale.inputs['Scale'].default_value=s.shell_width
        pos=n('GeometryNodeSetPosition',-370,110)
        link(src.outputs[0],pos.inputs['Geometry'])
        link(scale.outputs[0],pos.inputs['Offset'])
        flip=n('GeometryNodeFlipFaces',-140,110,'反转外壳')
        link(pos.outputs[0],flip.inputs[0])
        setmat=n('GeometryNodeSetMaterial',90,110,'墨色')
        setmat.inputs['Material'].default_value=mat
        link(flip.outputs[0],setmat.inputs[0])
        join=n('GeometryNodeJoinGeometry',325,310)
        link(src.outputs[0],join.inputs[0])
        link(setmat.outputs[0],join.inputs[0])
        output=n('NodeGroupOutput',570,310)
        link(join.outputs[0],output.inputs[0])
        return group
    except Exception:
        if group:
            bpy.data.node_groups.remove(group)
        bpy.data.materials.remove(mat)
        raise

def closed(mesh):
    # Reject sheets, open seams and non-manifold edges on the original mesh.
    # No BMesh copy, normal edits or topology changes.
    if not mesh.polygons or not mesh.edges:
        return False
    edge_ids=array('i',[0])*len(mesh.loops)
    mesh.loops.foreach_get('edge_index',edge_ids)
    counts=bytearray(len(mesh.edges))
    for i in edge_ids:
        if counts[i]>=2:
            return False
        counts[i]+=1
    return counts.count(2)==len(counts)

# Only opaque meshes with coherent whole-object selection are candidates.
def targets(plan):
    by_object={}
    for item in plan:
        by_object.setdefault(item.obj,[]).append(item)
    seen={}
    def safe_mesh(data):
        if data not in seen:
            seen[data]=closed(data)
        return seen[data]
    return [ob for ob,items in by_object.items()
            if len(items)==max(1,len(ob.material_slots))
            and all(convert.adapters.shell_safe(i.src) for i in items)
            and all(item.role not in {'SKY','WATER','CLOUD','LAND','ROCK','FOG','GRASS','GLASS','TRANSPARENT','LACE','ICE','EMISSION'} for item in items)
            and any(item.role not in {'INK','EYE','SCLERA','MOUTH','TEETH','EXPRESSION'} for item in items)
            and ob.matrix_world.to_3x3().determinant()>0 and safe_mesh(ob.data)
            and not any(m.type in {'FLUID','PARTICLE_SYSTEM','COLLISION','CLOTH','SOFT_BODY'}
                        for m in ob.modifiers)]

def apply(objs,s):
    if not objs:
        return []
    group=build(s)
    changes=[]
    try:
        for ob in objs:
            mod=modifier(ob)
            if mod:
                # Preserve the old node group to roll back a partial update.
                changes.append((ob,mod,mod.node_group))
            else:
                mod=ob.modifiers.new(NAME,'NODES')
                changes.append((ob,mod,None))
            mod.node_group=group
            mod.show_expanded=False
    except Exception:
        rollback(changes)
        raise
    return changes

def rollback(changes):
    for ob,mod,old in reversed(changes):
        if old is None:
            ob.modifiers.remove(mod)
        else:
            mod.node_group=old

def remove(obs):
    total=0
    for o in obs:
        if convert.eligible(o):
            m=modifier(o)
            if m:
                o.modifiers.remove(m)
                total+=1
    return total

class DAWNINK_OT_clear_shell(bpy.types.Operator):
    """只移除选中网格上由 Dawn Ink 生成的外描边修改器，保留材质"""
    bl_idname='dawn_ink.clear_shell'
    bl_label='移除所选外描边'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        return context.mode=='OBJECT' and context.scene.dawn_ink.scope=='ALL' and any(
            convert.eligible(ob) and modifier(ob) for ob in context.selected_objects)
    def execute(self,context):
        self.report({'INFO'},'已移除 %d 个描边修改器'%remove(context.selected_objects))
        return {'FINISHED'}
