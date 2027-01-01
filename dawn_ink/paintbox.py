# SPDX-License-Identifier: GPL-3.0-or-later
"""Small native, editable EEVEE cel palette for opaque clay and props."""
import bpy
from . import convert as cv,pencil as pe,profiles
RAMP='DI · 水粉色带'
FLAG='_di_ramp_07'
fields={
 'pen_shade':bpy.props.FloatVectorProperty(name='阴影',default=pe.linear('a56359'),subtype='COLOR',min=0.,max=1.),
 'pen_mid':bpy.props.FloatVectorProperty(name='固有色',default=pe.linear('e3aa78'),subtype='COLOR',min=0.,max=1.),
 'pen_light':bpy.props.FloatVectorProperty(name='亮面',default=pe.linear('ffebbf'),subtype='COLOR',min=0.,max=1.),
 'pen_box':bpy.props.BoolProperty(name='道具色带',default=False),
 'pen_third':bpy.props.BoolProperty(name='三阶',default=True),
}

def setup(m,swatches,positions=(0.,.32,.63)):
    m.use_nodes=True;t=m.node_tree;t.nodes.clear()
    def node(typ,x,y,title):
        item=t.nodes.new('ShaderNode'+typ)
        item.location=x,y;item.name=title;item.label=title
        return item
    df=node('BsdfDiffuse',-747,60,'白模受光')
    df.inputs['Color'].default_value=1.,1.,1.,1.
    light=node('ShaderToRGB',-522,60,'场景光与投影')
    bw=node('RGBToBW',-314,60,'明度')
    ramp=node('ValToRGB',-123,60,RAMP);ramp.width=272
    em=node('Emission',225,60,'锁定色带')
    out=node('OutputMaterial',449,60,'成片')
    ramp.color_ramp.interpolation='CONSTANT'
    a=ramp.color_ramp.elements
    a[0].position=0.;a[0].color=(*swatches[0],1.)
    a[1].position=positions[len(swatches)-1];a[1].color=(*swatches[-1],1.)
    if len(swatches)==3:a.new(positions[1]).color=(*swatches[1],1.)
    for n1,n2 in ((df,light),(light,bw),(bw,ramp),(ramp,em),(em,out)):
        t.links.new(n1.outputs[0],n2.inputs[0])
    for n in t.nodes:n.select=n==ramp
    t.nodes.active=ramp
    m.diffuse_color=(*swatches[len(swatches)//2],1.)
    m[FLAG]=True
    return ramp

def current(o):
    m=o.active_material if o and o.type=='MESH' else None
    if m and m.get(FLAG) and m.node_tree:
        n=m.node_tree.nodes.get(RAMP)
        if n and n.type=='VALTORGB':return n
    return None

def entry(ob):
    if not cv.eligible(ob):raise ValueError('请先选择本地可编辑的道具网格')
    i=ob.active_material_index
    if not ob.material_slots and ob.data.users>1:raise ValueError('共享网格请先添加原始材质槽')
    slot=ob.material_slots[i] if ob.material_slots else None
    old=ob.active_material
    link=slot.link if slot else 'NONE'
    if cv.managed(old):
        if not old.get(FLAG):raise ValueError('请先还原该槽已有的三渲二材质')
        src=old.get(cv.SOURCE)
        origin=old[cv.ORIGIN]
        if link!='OBJECT' or (old.get('_di_has_source') and not src) or (origin!='OBJECT' and ob.data.materials[i]!=src):
            raise ValueError('原始材质槽已改变，已保留当前材质')
    else:
        src=old;origin=link
    if src and (src.is_grease_pencil or src.library):raise ValueError('不能替换蜡笔或链接材质')
    role=profiles.classify(ob,src,cv.inspect(src)[0]) if src else 'GENERAL'
    return cv.Slot(ob,i,old,link,src,origin,role)

class DAWNINK_OT_paintbox(bpy.types.Operator):
    bl_idname='dawn_ink.paintbox'
    bl_label='道具色带'
    bl_options={'REGISTER','UNDO'}
    bl_description='只处理活动材质槽，用可编辑的纯色替代纹理。原材质保留在独立槽引用中'
    restore:bpy.props.BoolProperty(default=False,options={'SKIP_SAVE'})
    def execute(self,context):
        ob=context.active_object;s=context.scene.dawn_ink
        m=None
        try:
            if context.mode!='OBJECT':raise ValueError('请回到物体模式')
            e=entry(ob)
            if self.restore:
                if not e.old or not e.old.get(FLAG) or not cv.managed(e.old):raise ValueError('当前槽没有可还原的色带')
                cv.assign(ob,e.idx,e.origin,e.src,e.old.get(cv.BACKUP))
                return {'FINISHED'}
            if context.scene.render.engine!='BLENDER_EEVEE':raise ValueError('道具色带需要 EEVEE，请先切换渲染器')
            if s.pen_protect and pe.protected(ob):raise ValueError('角色面部已保护，请选择独立的景物网格')
            if e.old and e.old.get(FLAG):raise ValueError('请直接编辑现有色带，或还原后再建')
            backup=cv.inactive(e)
            m=bpy.data.materials.new('DI · 道具色带 / '+(e.src.name if e.src else ob.name))
            c=[tuple(s.pen_shade),tuple(s.pen_light)]
            if s.pen_third:c.insert(1,tuple(s.pen_mid))
            setup(m,c,positions=(0.,.32 if len(c)==3 else .48,.63))
            m[cv.MARK]='DawnInk.1';m[cv.ORIGIN]=e.origin;m[cv.ROLE]=e.role
            m['_di_has_source']=bool(e.src);m['_di_mode']='道具色带'
            if e.src:m[cv.SOURCE]=e.src
            if backup:m[cv.BACKUP]=backup
            cv.assign(ob,e.idx,'OBJECT',m)
        except Exception as ex:
            if m:
                if ob.active_material==m:cv.assign(ob,e.idx,e.origin,e.src,backup)
                if not m.users:bpy.data.materials.remove(m)
            self.report({'WARNING'},str(ex)[:144]);return {'CANCELLED'}
        return {'FINISHED'}

def draw(layout,ob,s):
    n=current(ob)
    box=layout.box()
    row=box.row(align=True)
    row.prop(s,'pen_box',text='道具色带  /  EEVEE',icon='TRIA_DOWN' if s.pen_box else 'TRIA_RIGHT',emboss=False)
    if not s.pen_box:return
    if n:
        box.template_color_ramp(n,'color_ramp',expand=True)
        if cv.managed(ob.active_material):box.operator('dawn_ink.paintbox',text='还原当前槽',icon='LOOP_BACK').restore=True
    else:
        box.label(text='当前材质槽会改用纯色色块',icon='INFO')
        row=box.row(align=True)
        row.prop(s,'pen_shade',text='')
        if s.pen_third:row.prop(s,'pen_mid',text='')
        row.prop(s,'pen_light',text='')
        row=box.row(align=True)
        row.prop(s,'pen_third',toggle=True)
        row.operator('dawn_ink.paintbox',text='建立可编辑色带').restore=False
