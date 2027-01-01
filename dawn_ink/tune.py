# SPDX-License-Identifier: GPL-3.0-or-later
"""Editable material inputs. No handlers, global update callbacks or scene drivers.

Every character gets its own instance of these native shader sockets. The
pass-through groups are read by Blender even when the extension is disabled.
"""
import bpy
ID='DI · Live 04'
DEFS={
    'trace_mix':('原图追光',0.,1.),'trace_span':('原纹行程',0.,1.8),'trace_gain':('原纹亮度',0.,2.5),
    'foil_power':('金属光泽',0.,2.),'foil_band':('亮边位置',-.94,.9),'foil_spread':('高光宽度',.15,2.),'foil_threshold':('暖金筛选',.01,.92),
    'pen_mix':('手绘比例',0.,1.),'pen_shift':('笔触横移',-.5,.5),'pen_slant':('发束斜向',-.7,.7),'pen_flecks':('细碎亮点',0.,2.),
    'act_strength':('表情跟随',0.,1.6),'act_eye':('眉眼修正',0.,1.6),'act_lip':('嘴角与下颌',0.,1.6),
    'sdf_offset':('脸影分界',-.5,.5),
    'sdf_soft':('脸影柔度',.001,.25),
    'sdf_y':('脸影高度',-.4,.4),
    'nose_power':('鼻侧小块影',0.,1.),
    'bangs_strength':('刘海影浓度',0.,1.),
    'bangs_height':('刘海影下缘',0.,1.),
    'hair_ink':('发片内描线',0.,1.),
    'hair_form':('发顶阴影平滑',0.,1.),
    'hair_sheen':('发丝光带亮度',0.,3.),
    'hair_break':('发束断光',0.,1.),
    'hair_aniso':('各向异性',0.,1.),
    'hair_travel':('光带偏移',-.32,.32),
    'hair_follow':('追光幅度',0.,1.6),
    'hair_echo':('第二光带',0.,1.),
    'hair_tip':('发梢渐变',0.,1.),
    'hair_relief':('原画亮斑抑制',0.,1.),
    'hair_width':('光带宽度',.005,.45),
    'brow_visibility':('透眉强度',0.,.88),
    'eye_visibility':('透睫强度',0.,.75),
    'hair_paint':('亮带遮罩',0.,1.),
    'iris_rim':('虹膜外圈压暗',0.,1.),
    'iris_gradient':('瞳孔渐变',0.,1.),
    'eye_glint':('独立眼神光',0.,1.)}
TITLES={'FACE':'脸部与投影','HAIR':'头发','EYE':'眼睛','BROW':'眉睫','METAL':'金属分区'}

def fields(kind,s,fit):
    keys=[]
    if kind=='METAL':keys+=['foil_power','foil_band','foil_spread','foil_threshold']
    if kind=='FACE':
        if s.sdf_mode!='PROXY':
            keys+=['sdf_offset','sdf_soft']
            if s.sdf_mode!='MAP':keys.append('sdf_y')
        if fit:keys.append('nose_power')
        if fit and fit.get('motion'):keys+=['act_strength','act_eye','act_lip']
        if s.bangs:keys+=['bangs_strength','bangs_height']
    if kind.startswith('HAIR'):
        if kind=='HAIR':keys.append('hair_form')
        keys+=['hair_sheen','hair_break','hair_aniso','hair_paint','hair_ink']
        if s.hair_v2:keys+=['hair_travel','hair_follow','hair_width','hair_echo','hair_tip','hair_relief']
        if s.hair_v2 and s.pen_enable:keys+=['pen_mix','pen_shift','pen_slant','pen_flecks']
    if kind=='BROW':keys+=['brow_visibility','eye_visibility']
    if kind=='EYE':keys+=['iris_rim','iris_gradient','eye_glint']
    return keys

def create(g,s,kind,fit,recovered=False):
    keys=fields(kind,s,fit)
    if recovered and kind=='HAIR':keys+=['trace_mix','trace_span','trace_gain']
    if not keys:return
    title=TITLES.get(kind,'头发')
    child=bpy.data.node_groups.new('Dawn Ink · 调节 '+title,'ShaderNodeTree')
    try:
        for key in keys:
            label,lo,hi=DEFS[key]
            for direction in ('INPUT','OUTPUT'):
                x=child.interface.new_socket(name=label,in_out=direction,socket_type='NodeSocketFloat')
                x.min_value=lo
                x.max_value=hi
                x.default_value=float(getattr(s,key))
        i=child.nodes.new('NodeGroupInput')
        o=child.nodes.new('NodeGroupOutput')
        i.location=(-210.,0.);o.location=(210.,0.)
        for k in range(len(keys)):child.links.new(i.outputs[k],o.inputs[k])
        child['_di_controls']=' '.join(keys)
        node=g.nodes.new('ShaderNodeGroup')
        node.node_tree=child
        node.name=ID
        node.width=235
        node.label='实时调节 · '+title
        node.location=(-4030.,3100. if kind!='HAIR' else 1490.)
        node.use_custom_color=True
        node.color=(.12,.23,.33)
        node['_di_controls']=' '.join(keys)
        node['_di_role']='HAIR' if kind.startswith('HAIR') else kind
        for k,key in enumerate(keys):
            node.inputs[k].default_value=float(getattr(s,key))
    except Exception:
        if not child.users:bpy.data.node_groups.remove(child)
        raise

def val(g,s,key):
    node=g.nodes.get(ID)
    socket=node.outputs.get(DEFS[key][0]) if node else None
    return socket if socket is not None else getattr(s,key)

def nodes(ob):
    if ob is None or ob.type!='MESH':return []
    from . import convert
    result=[]
    seen=set()
    order=sorted(range(len(ob.material_slots)),key=lambda i:0 if i==ob.active_material_index else 1)
    for idx in order:
        mat=ob.material_slots[idx].material
        if not convert.managed(mat) or not mat.node_tree:continue
        head=mat.node_tree.nodes.get('Dawn Ink')
        g=getattr(head,'node_tree',None)
        if not g or g in seen or not g.is_editable:continue
        seen.add(g)
        rig=g.nodes.get('DI · Alloy controls')
        if rig and rig.node_tree and rig.node_tree not in seen:
            ctr=rig.node_tree.nodes.get(ID)
            if ctr and ctr.node_tree and ctr.get('_di_role')=='METAL':
                seen.add(rig.node_tree)
                result.append(('METAL',mat.name,ctr,ctr.get('_di_controls','').split()))
        node=g.nodes.get(ID)
        if not node or not getattr(node,'node_tree',None):continue
        keys=node.get('_di_controls','').split()
        role=node.get('_di_role')
        if (not keys or role not in TITLES or any(key not in DEFS for key in keys)
                or len(node.inputs)!=len(keys) or len(node.node_tree.interface.items_tree)!=2*len(keys)):continue
        if any(socket.name!=DEFS[key][0] for socket,key in zip(node.inputs,keys)):continue
        result.append((role,mat.name,node,keys))
    from . import normals
    mod=normals.modifier(ob)
    if mod:
        g=mod.node_group
        for i in range(g.get('_di_brow_count',0)):
            mat=g.get('_di_brow_mat_'+str(i))
            if not mat or not mat.node_tree or not mat.is_editable:continue
            node=mat.node_tree.nodes.get(ID)
            if node and node.node_tree:result.append(('BROW',mat.name,node,node.get('_di_controls','').split()))
    return sorted(result,key=lambda item:list(TITLES).index(item[0]))

def copy_to_settings(ob,s):
    seen=set()
    for _,_,node,keys in nodes(ob):
        for socket,key in zip(node.inputs,keys):
            if key not in seen and not socket.is_linked:
                setattr(s,key,socket.default_value)
                seen.add(key)
    return len(seen)

def reset(ob):
    count=0
    for _,_,node,keys in nodes(ob):
        defaults={x.name:x.default_value for x in node.node_tree.interface.items_tree
                  if x.item_type=='SOCKET' and x.in_out=='INPUT' and hasattr(x,'default_value')}
        for socket in node.inputs:
            if socket.name in defaults and not socket.is_linked:
                socket.default_value=defaults[socket.name];count+=1
    return count

class DAWNINK_OT_tune(bpy.types.Operator):
    """将当前角色的实时调节值带回面板，或退回上次套用时的状态。同类多组时取活动槽优先"""
    bl_idname='dawn_ink.tune'
    bl_label='实时材质调节'
    bl_options={'REGISTER','UNDO'}
    action:bpy.props.EnumProperty(name='操作',items=[
        ('KEEP','记入面板','复制当前调节值到画风参数，同一分类优先使用活动槽'),
        ('RESET','复位试调','还原当前物体上次套用画风时的调节值')])
    @classmethod
    def poll(cls,context):
        return bool(context.mode=='OBJECT' and nodes(context.active_object))
    def execute(self,context):
        ob=context.active_object
        if self.action=='KEEP':
            count=copy_to_settings(ob,context.scene.dawn_ink)
            self.report({'INFO'},'已记入面板 · %d 项'%count)
        else:
            count=reset(ob)
            self.report({'INFO'},'已复位本次试调 · %d 项'%count)
        return {'FINISHED'}

def draw(layout,context,ob,s):
    if not ob or ob.type!='MESH' or not ob.select_get() or context.mode!='OBJECT':return
    group=nodes(ob)
    if not group:return
    box=layout.box()
    box.prop(s,'live_panel',icon='TRIA_DOWN' if s.live_panel else 'TRIA_RIGHT',emboss=False)
    if not s.live_panel:return
    box.label(text='直接调节当前材质，渲染预览可见',icon='SHADING_RENDERED')
    tabs=list(dict.fromkeys(item[0] for item in group))
    if len(tabs)>1:
        bar=box.row(align=True)
        for role in tabs:bar.prop_enum(s,'live_tab',role)
    active=s.live_tab if s.live_tab in tabs else tabs[0]
    for role,name,node,keys in group:
        if role!=active:continue
        title=TITLES[role]
        if sum(k==role for k,n,b,v in group)>1:title+=' · '+name
        box.label(text=title)
        col=box.column(align=True)
        for socket in node.inputs:
            row=col.row()
            row.enabled=not socket.is_linked
            row.prop(socket,'default_value',text=socket.name,slider=True)
    box.label(text='再次套用前，点「记入面板」保留数值')
    row=box.row(align=True)
    row.operator('dawn_ink.tune',text='记入面板',icon='CHECKMARK').action='KEEP'
    row.operator('dawn_ink.tune',text='复位试调',icon='LOOP_BACK').action='RESET'
