# SPDX-License-Identifier: GPL-3.0-or-later
"""Lazy preview branches. Keep the switch on the modifier, never on shared data."""
import bpy
from .shaders import new
TAG='_di_preview_socket'
def choose(tree,full,draft,x=2600,y=1120):
    if full==draft:return full
    add=lambda t,i,j,label='':new(tree,t,x+i,y+j,label)
    link=tree.links.new
    item=tree.interface.new_socket(name='快速预览',in_out='INPUT',socket_type='NodeSocketBool')
    item.default_value=False
    item.description='仅限视口。F12 会计算完整投影。'
    if hasattr(item,'force_non_field'):item.force_non_field=True
    tree[TAG]=item.identifier
    src=add('NodeGroupInput',-690,90)
    inp=next(s for s in src.outputs if s.identifier==item.identifier)
    for s in src.outputs:
        if s!=inp and s.enabled:s.hide=True
    test=add('GeometryNodeIsViewport',-690,-105,'仅视口')
    both=add('FunctionNodeBooleanMath',-450,120,'视口且要求快速预览')
    both.operation='AND'
    link(inp,both.inputs[0]);link(test.outputs[0],both.inputs[1])
    switch=add('GeometryNodeSwitch',-205,245,'成片保留完整运算')
    switch.input_type='GEOMETRY'
    link(both.outputs[0],switch.inputs['Switch'])
    link(full,switch.inputs['False']);link(draft,switch.inputs['True'])
    return switch.outputs[0]

def overlay(tree,source,sel,offset):
    add=lambda typ,x,y,label='':new(tree,typ,x,y,label)
    link=tree.links.new
    boundary=add('GeometryNodeMeshFaceSetBoundaries',-205,-220,'按材质边界分离')
    link(sel,boundary.inputs[0])
    split=add('GeometryNodeSplitEdges',20,-260)
    link(source,split.inputs[0])
    link(boundary.outputs[0],split.inputs[1])
    faces=add('GeometryNodeFieldOnDomain',15,-480)
    faces.data_type='BOOLEAN';faces.domain='FACE'
    link(sel,faces.inputs[0])
    pos=add('GeometryNodeSetPosition',260,-245,'保留重合面偏移')
    link(split.outputs[0],pos.inputs[0]);link(faces.outputs[0],pos.inputs['Selection'])
    link(offset,pos.inputs['Offset'])
    return pos.outputs[0]

def targets(ob):
    if not ob or ob.type!='MESH':return []
    found=[]
    for md in ob.modifiers:
        if md.type!='NODES' or not md.node_group:continue
        key=md.node_group.get(TAG)
        if not key:continue
        item=getattr(md.properties.inputs,key,None)
        if item and hasattr(item,'value'):found.append((md,item))
    return found

def set_fast(ob,enabled):
    pairs=targets(ob)
    if not pairs:raise ValueError('请先从画风页重新应用预设')
    saved=[]
    try:
        for md,key in pairs:
            saved.append((md,key,key.value))
            key.value=bool(enabled)
        ob.update_tag(refresh={'DATA'})
    except Exception:
        for md,key,value in saved:key.value=value
        ob.update_tag()
        raise

class DAWNINK_OT_preview(bpy.types.Operator):
    """简化视口的刘海和眉毛投影及重合面计算。F12 自动使用完整质量"""
    bl_idname='dawn_ink.preview'
    bl_label='切换视口质量'
    bl_options={'REGISTER','UNDO'}
    fast:bpy.props.BoolProperty(name='快速预览',default=False)
    def execute(self,context):
        ob=context.active_object
        if not ob or ob.type!='MESH' or ob.library:return {'CANCELLED'}
        try:set_fast(ob,self.fast)
        except Exception as err:
            self.report({'WARNING'},str(err));return {'CANCELLED'}
        return {'FINISHED'}

def draw(layout,ob):
    pairs=targets(ob)
    if not pairs:return
    values=[bool(k.value) for m,k in pairs]
    r=layout.row(align=True)
    r.operator('dawn_ink.preview',text='完整预览',icon='RESTRICT_RENDER_OFF',depress=not any(values)).fast=False
    r.operator('dawn_ink.preview',text='快速预览',icon='PLAY',depress=all(values)).fast=True
    if any(values):layout.label(text='简化投影仅限视口，F12 保留完整效果',icon='INFO')
