# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-slot art direction. Values are native sockets on a private material instance."""
import bpy,json
from . import convert,profiles
BASE='_di_baseline11'
clipboard={}
CONTROLS=('暗部乘色','阴影深度','分界','局部脸影','亮面','高光','高光色','高光宽幅','边缘光','内描线','内线浓度','墨线颜色','雾量')
LABEL={'内描线':'内描线宽度','高光':'高光强度','高光宽幅':'高光宽度','分界':'明暗分界','局部脸影':'脸影偏移','暗部乘色':'阴影颜色','墨线颜色':'内描线色'}
def nodes(m):
    if convert.managed(m) and m.node_tree:
        return [n for n in m.node_tree.nodes if n.type=='GROUP' and n.node_tree and n.node_tree.get('_di_slot_11')]
    return []
def values(m):
    found=nodes(m)
    if not found:return {}
    return {k:found[0].inputs[k] for k in CONTROLS if k in found[0].inputs and not found[0].inputs[k].is_linked}
def read(m):
    def data(v):
        return v if isinstance(v,(int,float)) else list(v)
    return {k:data(x.default_value) for k,x in values(m).items()}
def set_values(m,data):
    for n in nodes(m):
        for k,v in data.items():
            if k in CONTROLS and k in n.inputs and not n.inputs[k].is_linked:n.inputs[k].default_value=v
def differences(m):
    if not m or BASE not in m:return {}
    try:base=json.loads(m[BASE])
    except (TypeError,ValueError):return {}
    return {k:v for k,v in read(m).items()if k in base and base[k]!=v}
def init(m,old):
    if not nodes(m):return
    m[BASE]=json.dumps(read(m),ensure_ascii=False)
    if not old or not convert.managed(old) or old.get(convert.ROLE)!=m.get(convert.ROLE):return
    set_values(m,differences(old))
    # Reusing the same role preserves animated slot sockets on an update.
    ad=old.node_tree.animation_data
    if ad and ad.action and old.get('_di_slot_keys') and nodes(old) and nodes(old)[0].name==nodes(m)[0].name:
        copy=m.node_tree.animation_data_create()
        copy.action=ad.action
        if ad.action_slot:copy.action_slot=ad.action_slot
        m['_di_slot_keys']=True

def material(C):
    ob=C.active_object
    if convert.eligible(ob) and ob.mode=='OBJECT':return ob.active_material

def present(m):
    kind=nodes(m)[0].node_tree.get('_di_slot_11')
    slots=list(CONTROLS)
    slots.remove('分界' if kind=='FACE'else'局部脸影')
    if m.get(convert.ROLE) not in profiles.ENV:slots.remove('雾量')
    return slots

class DAWNINK_OT_slot_edit(bpy.types.Operator):
    bl_idname='dawn_ink.slot_edit'
    bl_label='当前材质槽'
    bl_description='只作用于当前材质实例。重置还原上次套用时的数值，不删除已有关键帧'
    bl_options={'REGISTER','UNDO'}
    mode:bpy.props.EnumProperty(name='操作',items=[('COPY','复制','复制当前调节值'),('PASTE','粘贴','传给当前槽'),('RESET','重置','回到当前画风初始值'),('PRIVATE','独立副本','分开复用的材质实例'),('KEY','插帧','为当前可见调节项设置关键帧')])
    @classmethod
    def poll(cls,C):return bool(nodes(material(C)))
    def execute(self,C):
        m=material(C);ob=C.active_object
        if self.mode=='COPY':
            clipboard.clear();clipboard.update(read(m))
            self.report({'INFO'},'已复制当前材质的光影参数');return {'FINISHED'}
        if self.mode=='PASTE' and not clipboard:
            self.report({'WARNING'},'请先复制材质参数');return {'CANCELLED'}
        if m.users>1 or self.mode=='PRIVATE':
            m=m.copy()
            ob.material_slots[ob.active_material_index].material=m
        if self.mode=='RESET':set_values(m,json.loads(m[BASE]))
        elif self.mode=='PASTE':set_values(m,{k:v for k,v in clipboard.items() if k in present(m)})
        elif self.mode=='KEY':
            ad=m.node_tree.animation_data
            if ad and ad.action and ad.action.users>1:
                slot=ad.action_slot.identifier if ad.action_slot else None
                ad.action=ad.action.copy()
                if slot:
                    cur=next((x for x in ad.action.slots if x.identifier==slot),None)
                    if cur:ad.action_slot=cur
            for key,sock in values(m).items():
                if key in present(m):sock.keyframe_insert(data_path='default_value',group='Dawn · 当前槽')
            m['_di_slot_keys']=True
            self.report({'INFO'},'当前材质已插入关键帧 · '+str(C.scene.frame_current))
        return {'FINISHED'}

class DAWNINK_OT_slot_style(bpy.types.Operator):
    bl_idname='dawn_ink.slot_style'
    bl_label='应用当前槽分类'
    bl_description='仅处理活动槽，保留场景范围选择。选择自动时重新判断分类'
    bl_options={'REGISTER','UNDO'}
    revert:bpy.props.BoolProperty(default=False)
    @classmethod
    def poll(cls,C):return convert.eligible(C.active_object) and C.mode=='OBJECT' and C.active_object.select_get()
    def execute(self,C):
        s=C.scene.dawn_ink
        old=(s.scope,s.category,s.use_template)
        try:
            from .operators import execute_change
            s.scope='SLOT';s.category=s.slot_type;s.use_template=False
            return execute_change(self,C,self.revert)
        finally:s.scope,s.category,s.use_template=old

def draw(l,C,ob,s):
    if not convert.eligible(ob)or not ob.material_slots:
        l.label(text='请选中角色的网格部件',icon='MESH_DATA')
        return
    l.template_list('MATERIAL_UL_matslots','DawnInkSlots',ob,'material_slots',ob,'active_material_index',rows=3,maxrows=5)
    m=ob.active_material
    box=l.box()
    if convert.managed(m):
        role=m.get(convert.ROLE,'GENERAL')
        box.label(text=profiles.LOOKS[role].label,icon='MATERIAL')
        box.label(text=m.get('_di_reason',''))
    else:box.label(text='尚未处理 · '+(m.name if m else '空槽'),icon='INFO')
    box.prop(s,'slot_type',text='')
    r=box.row(align=True)
    r.operator('dawn_ink.slot_style',text='应用到此槽',icon='CHECKMARK')
    cell=r.row(align=True);cell.enabled=convert.managed(m)
    cell.operator('dawn_ink.slot_style',text='还原此槽',icon='LOOP_BACK').revert=True
    sockets=values(m)
    if not sockets:
        if convert.managed(m):l.label(text='直通材质或旧版材质没有局部控件',icon='INFO')
        return
    if m.users>1:
        l.operator('dawn_ink.slot_edit',text='先分离共享材质',icon='DUPLICATE').mode='PRIVATE'
        return
    r=l.row(align=True)
    for mode,title in (('COPY','复制'),('PASTE','粘贴'),('RESET','重置'),('KEY','插帧')):
        x=r.row(align=True)
        x.enabled=(mode!='PASTE' or bool(clipboard))
        x.operator('dawn_ink.slot_edit',text=title).mode=mode
    changed=differences(m)
    l.label(text='局部修改 %d 项 · 同类更新保留'%len(changed),icon='SETTINGS')
    allowed=present(m)
    if len(nodes(m))>1:l.label(text='混合材质 · 面板编辑第一条分支',icon='INFO')
    for k in allowed:
        if k not in sockets:continue
        if k in ('暗部乘色','高光','内描线'):box=l.box().column(align=True)
        v=sockets[k]
        r=box.row(align=True)
        r.use_property_split=v.type=='RGBA'
        r.prop(v,'default_value',text=LABEL.get(k,k),slider=v.type!='RGBA')
    l.label(text='内线宽度按表面角度计算',icon='INFO')
    l.label(text='整幅轮廓请在「画风」页调节')
classes=(DAWNINK_OT_slot_style,DAWNINK_OT_slot_edit)

