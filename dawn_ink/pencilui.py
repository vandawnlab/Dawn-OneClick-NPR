# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional overlays, with no changes to the material graph or compositor."""
import bpy
from . import pencil as pe,paintbox
P=bpy.props
fields={
 'pen_depth':P.BoolProperty(name='新建时启用 Z 通道',default=True,description='为当前视图层添加深度以遮挡背面笔迹，不修改合成节点'),
 'pen_scope':P.EnumProperty(name='勾线范围',items=[('OBJECT','物体','当前网格'),('COLLECTION','集合','使用指定的环境集合'),('SCENE','场景','按场景相机计算可见轮廓')]),
 'pen_source':P.PointerProperty(name='景物',type=bpy.types.Collection),
 'pen_protect':P.BoolProperty(name='保护五官和立体像素',default=True,description='范围中有已识别的脸部、眼睛、嘴巴或像素小人时停止，避免脏线'),
 'pen_tone':P.EnumProperty(name='笔色',items=[('LEAF','苔绿',''),('SIENNA','赭石',''),('PLUM','梅紫',''),('BLUE','靛蓝',''),('CREAM','米白',''),('OWN','自定','')]),
 'pen_draw_color':P.FloatVectorProperty(name='自定笔色',subtype='COLOR',min=0.,max=1.,default=pe.linear('58473b')),
 'pen_radius':P.FloatProperty(name='轮廓半径',subtype='DISTANCE',default=.003,min=.00001,soft_max=.03,max=1.,precision=5),
 'pen_alpha':P.FloatProperty(name='不透明度',min=0.,max=1.,default=1.),
 'pen_dotted':P.BoolProperty(name='手绘用点线',default=False,description='只在主动绘制的蜡笔笔画上使用点状模式'),
 'pen_offset':P.FloatProperty(name='轮廓深度偏移',subtype='DISTANCE',default=.006,min=0.,soft_max=.08,max=1.,precision=4),
 'pen_angles':P.BoolProperty(name='折痕',default=False),
 'pen_cross':P.BoolProperty(name='相交',default=False),
 'pen_seams':P.BoolProperty(name='材质边界',default=False),
 'pen_lift':P.FloatProperty(name='表面偏移',min=0.,max=.5,soft_max=.06,precision=4,default=.003),
 'pen_factor':P.FloatProperty(name='手绘线宽倍率',min=.001,soft_max=3.,max=25.,default=1.),
}
fields.update(paintbox.fields)
class DAWNINK_OT_pencil(bpy.types.Operator):
    bl_idname='dawn_ink.pencil'
    bl_label='景物蜡笔'
    bl_options={'REGISTER','UNDO'}
    action:P.EnumProperty(items=[
        ('AUTO','生成或更新轮廓','原生线条画修改器，使用场景相机'),
        ('HAND','准备手绘层','独立蜡笔跟随道具的整体变换，不投影到骨骼变形'),
        ('PAINT','贴面绘制','在表面绘制，完成后请点回到物体'),
        ('BACK','回到物体','还原本工具更改的放置模式和表面偏移'),
        ('FOCUS','选中轮廓','选中按当前范围生成的蜡笔对象'),
        ('PICK','选中手绘','选中当前网格的手绘对象'),
        ('RETURN','选回源网格','选中当前蜡笔所附着的物体'),
        ('COLOR','新建笔色','新增一支独立笔色，保留原有的笔画'),
        ('STYLE','更新当前笔色','更新当前蜡笔材质与修改器'),
        ('DEPTH','修正蜡笔遮挡','仅处理本插件的笔层。取消在前面显示，使用 3D 顺序和第零遮挡层，启用当前视图层的 Z 通道'),
    ])
    @classmethod
    def description(cls,context,props):
        tips=cls.__annotations__['action'].keywords.get('items',())
        return next((line[2] for line in tips if line[0]==props.action),cls.bl_label)
    def execute(self,context):
        sc=context.scene;s=sc.dawn_ink;ob=context.active_object;a=self.action
        try:
            if a=='BACK':
                pe.end(context);return {'FINISHED'}
            if context.mode!='OBJECT':raise ValueError('请先回到物体模式')
            if a=='DEPTH':
                n=0
                for x in sc.objects:
                    if pe.marked(x) and x.is_editable and x.data.is_editable:
                        x.show_in_front=False;x.data.stroke_depth_order='3D'
                        mod=pe.modifier(x)
                        if mod and mod.type=='LINEART' and not mod.is_baked:
                            mod.use_multiple_levels=False;mod.level_start=0;mod.level_end=0
                        n+=1
                if not n:raise ValueError('没有本插件创建的蜡笔')
                context.view_layer.use_pass_z=True
                self.report({'INFO'},'已检查 %d 个蜡笔对象，已开启 Z 通道'%n)
                return {'FINISHED'}
            if a in {'FOCUS','PICK'}:
                kind=pe.AUTO if a=='FOCUS' else pe.HAND
                scope,target=pe.source(context,s,kind,False)
                p=pe.find(sc,kind,scope,target)
                if not p:raise ValueError('当前范围还没有对应的笔层')
                pe.focus(context,p)
            elif a=='RETURN':
                if not pe.marked(ob) or ob.get(pe.SCOPE)!='OBJECT':raise ValueError('请选中单个网格的笔层')
                pe.focus(context,ob.get(pe.TARGET))
            elif a=='COLOR':
                if not pe.marked(ob,pe.HAND):raise ValueError('请先选中手绘蜡笔')
                mat=pe.ink(ob,pe.color(s),s.pen_dotted)
                mat.grease_pencil.color=(*pe.color(s),s.pen_alpha)
            elif a=='STYLE':
                if not pe.marked(ob):raise ValueError('请先选中蜡笔')
                pe.set_style(ob,s)
            elif a=='PAINT' and sc.get('_di_place_07'):raise ValueError('请先结束上次贴面绘制')
            else:
                p,fresh=pe.paper(context,s,pe.AUTO if a=='AUTO' else pe.HAND)
                if s.pen_depth:context.view_layer.use_pass_z=True
                if not fresh and a=='AUTO':pe.set_style(p,s)
                if a=='PAINT':
                    try:pe.place(context,p)
                    except Exception as err:
                        if not fresh:raise
                        self.report({'WARNING'},'已准备图层，请手动切换绘制模式。'+str(err)[:100])
                        return {'FINISHED'}
                else:self.report({'INFO'},('新建' if fresh else '沿用')+'  '+p.name)
        except Exception as err:
            self.report({'WARNING'},str(err)[:180]);return {'CANCELLED'}
        return {'FINISHED'}
classes=(DAWNINK_OT_pencil,paintbox.DAWNINK_OT_paintbox)

def button(layout,act,title,icon='NONE'):
    layout.operator('dawn_ink.pencil',text=title,icon=icon).action=act

def draw(l,c,o,s):
    if c.scene.get('_di_place_07'):
        col=l.box().column()
        col.label(text='贴面绘制中',icon='GREASEPENCIL')
        col.prop(c.scene.tool_settings,'gpencil_surface_offset',text='表面偏移')
        col.label(text='完成后还原绘制设置')
        r=col.row();r.scale_y=1.46;button(r,'BACK','回到物体','LOOP_BACK')
    col=l.column(align=True);row=col.row(align=True)
    row.prop(s,'pen_tone',text='');row.prop(s,'pen_alpha',slider=True,text='墨量')
    if s.pen_tone=='OWN':col.prop(s,'pen_draw_color',text='')
    col.prop(s,'pen_protect');col.prop(s,'pen_depth')
    if not pe.marked(o):paintbox.draw(l,o,s)
    if pe.marked(o):
        b=l.box();b.label(text=o.name,icon='GREASEPENCIL')
        m=pe.modifier(o)
        a=pe.marked(o,pe.AUTO)
        mat=m.target_material if a and m else o.active_material
        if mat and mat.grease_pencil:b.prop(mat.grease_pencil,'color',text='当前墨色')
        if m:b.prop(m,'radius' if a else 'thickness_factor',text='实际半径' if a else '线宽倍率')
        row=b.row(align=True)
        button(row,'STYLE','应用笔色')
        if not a:button(row,'COLOR','新增笔色','ADD')
        if o.get(pe.SCOPE)=='OBJECT':button(b,'RETURN','选回源网格','RESTRICT_SELECT_OFF')
    box=l.box();box.label(text='相机轮廓  /  Line Art',icon='CAMERA_DATA')
    col=box.column(align=True)
    col.prop(s,'pen_scope',expand=True)
    if s.pen_scope=='COLLECTION':col.prop(s,'pen_source')
    col.prop(s,'pen_radius');col.prop(s,'pen_offset')
    row=col.row(align=True)
    for k in ('pen_angles','pen_cross','pen_seams'):row.prop(s,k,toggle=True)
    row=box.row(align=True);row.scale_y=1.25
    button(row,'AUTO','生成或更新轮廓','MODIFIER');button(row,'FOCUS','选中')
    if not c.scene.camera:box.label(text='勾线需要场景相机',icon='ERROR')
    box=l.box();box.label(text='手绘细节  /  Surface',icon='GREASEPENCIL')
    col=box.column(align=True)
    col.prop(s,'pen_lift');col.prop(s,'pen_factor',slider=True);col.prop(s,'pen_dotted')
    row=col.row(align=True);button(row,'HAND','准备独立图层');button(row,'PICK','选中')
    row=box.row();row.scale_y=1.28;button(row,'PAINT','开始贴面绘制','BRUSH_DATA')
    box.label(text='适合静态道具，不跟随局部变形')
    row=l.row(align=True)
    row.prop(c.view_layer,'use_pass_z',text='Z 通道')
    button(row,'DEPTH','修正蜡笔遮挡','HIDE_OFF')
    l.label(text='轮廓会从场景相机计算',icon='INFO')
