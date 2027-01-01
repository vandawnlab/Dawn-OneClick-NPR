# SPDX-License-Identifier: GPL-3.0-or-later
"""Two scales for pixel styles. The live compositor never modifies the mesh."""
import bpy
from . import aperture
KEY='DI · 角色像素高度'
def live(s,context):
    from . import screenink
    sc=s.id_data
    if not sc or s.pixel_grid!='SPRITE':return
    tree=sc.compositing_node_group
    fx=screenink._effect(tree)
    group=fx.node_tree if fx else None
    if not group or not group.is_editable or group.users>1 or tree.users>1:return
    node=group.nodes.get(KEY)
    if node and node.type=='MATH' and node.operation=='DIVIDE' and not node.inputs[1].is_linked:
        node.inputs[1].default_value=float(s.pixel_height)
        group.update_tag()

fields={
 'pixel_grid':bpy.props.EnumProperty(name='像素尺寸依据',items=[('BLOCK','固定方块','按原图像素设置每格宽度'),('SPRITE','2D 精灵','按相机中的角色高度折算，输出时保留正方形网格')]),
 'pixel_height':bpy.props.IntProperty(name='角色像素高度',description='越小越复古。合成使用整数像素格，透明 PNG 按精确高度导出',default=64,min=48,max=512,soft_min=48,soft_max=192,update=live,options=set()),
 'pixel_coverage':bpy.props.FloatProperty(name='画面占高',min=.05,max=1.,default=1.,precision=3,options={'HIDDEN'}),
 'sprite_fold':bpy.props.BoolProperty(name='导出精灵',default=False,options={'SKIP_SAVE'}),
 'sprite_frames':bpy.props.IntProperty(name='图集帧数',min=2,max=300,soft_max=150,default=8),
 'sprite_step':bpy.props.IntProperty(name='采样间隔',min=1,max=120,default=2),
 'sprite_columns':bpy.props.IntProperty(name='图集列数',min=1,max=32,soft_max=16,default=4),
 'sprite_colors':bpy.props.IntProperty(name='精灵色数上限',min=6,max=128,soft_min=8,soft_max=64,default=24),
 'sprite_face':bpy.props.BoolProperty(name='保留眼神和口型',default=True,description='透明导出时以可识别的正面虹膜和口型为参照，保留小尺寸表情'),
 'sprite_ink':bpy.props.BoolProperty(name='单像素外轮廓',default=True),
 'sprite_ink_color':bpy.props.FloatVectorProperty(name='精灵线色',subtype='COLOR_GAMMA',size=3,default=(.136,.102,.184),min=0.,max=1.),
 'sprite_index':bpy.props.BoolProperty(name='同时导出 JSON 帧表',description='写入每格左上角、尺寸、场景帧和播放速度。和 PNG 一样不会覆盖同名文件',default=True),
 'sprite_stable':bpy.props.BoolProperty(name='图集抑制色块闪烁',default=True,description='5 帧以上，修正只出现一帧的轻微色阶反跳，保留强对比变化和轮廓'),
 'sprite_isolate':bpy.props.BoolProperty(name='导出时只显示所选网格',default=True,description='临时隐藏其他可编辑的网格、曲线和文字，完成或失败后还原'),
}
def dynamic(s,group,node,put,math,img,right):
    info=node('CompositorNodeImageInfo',right-1060,-1370,'当前图像分辨率')
    put(info.inputs[0],img)
    split=node('ShaderNodeSeparateXYZ',right-850,-1370,'取当前画幅高度')
    put(split.inputs[0],info.outputs['Dimensions'])
    height=math('MULTIPLY',right-640,-1370,split.outputs[1],s.pixel_coverage,'角色所占的原图高度')
    ratio=math('DIVIDE',right-430,-1370,height,float(s.pixel_height),'目标像素高度')
    ratio.node.name=KEY
    rounded=math('ROUND',right-220,-1370,ratio,0.,'整数放大')
    return math('MAXIMUM',right,-1370,rounded,1.,'至少一个屏幕像素')

def measure(context,s):
    objs=[o for o in context.selected_objects if o.type=='MESH' and not o.hide_render]
    if not objs and context.active_object:objs=[context.active_object]
    s.pixel_coverage=aperture.coverage(context,objs)
    return s.pixel_coverage

def approx(s):
    r=s.id_data.render
    lines=r.resolution_y*r.resolution_percentage*.01*s.pixel_coverage
    size=max(1,round(lines/max(1,s.pixel_height)))
    return size,round(lines/size)

class DAWNINK_OT_grid(bpy.types.Operator):
    """只更新屏幕效果，不重建材质。相机或构图改变后可重新测量"""
    bl_idname='dawn_ink.grid'
    bl_label='像素预览'
    bl_options={'REGISTER','UNDO'}
    height:bpy.props.IntProperty(name='角色高度',min=0,max=512,default=64)
    def execute(self,context):
        from . import screenink
        s=context.scene.dawn_ink
        prev=(s.pixel_grid,s.pixel_height,s.pixel_coverage,s.pixel_mode,s.sprite_colors)
        try:
            s.pixel_mode=True
            if self.height:
                s.pixel_grid='SPRITE'
                s.pixel_height=max(48,self.height)
                s.sprite_colors=24 if s.pixel_height<96 else 32
                measure(context,s)
            else:s.pixel_grid='BLOCK'
            screenink._update(context)
        except Exception as e:
            s.pixel_grid,s.pixel_height,s.pixel_coverage,s.pixel_mode,s.sprite_colors=prev
            self.report({'WARNING'},str(e)[:150])
            return {'CANCELLED'}
        self.report({'INFO'},'2D 精灵 · 每格 %d 像素，角色约 %d 格'%approx(s) if self.height else '已切回固定像素块')
        return {'FINISHED'}

def draw(l,s):
    from . import screenink
    flag=s.pixel_grid=='SPRITE'
    r=l.row(align=True)
    r.operator('dawn_ink.grid',text='固定方块',depress=not flag).height=0
    r.operator('dawn_ink.grid',text='2D 精灵',depress=flag).height=s.pixel_height
    if not flag:
        l.prop(s,'pixel_size',slider=True)
        return
    box=l.box()
    bar=box.row(align=True)
    for n in (192,128,96,64,48):
        bar.operator('dawn_ink.grid',text=str(n),depress=s.pixel_height==n).height=n
    box.prop(s,'pixel_height',slider=True)
    row=box.row(align=True)
    row.label(text='合成约 %d 格  ·  %d×'%(approx(s)[1],approx(s)[0]))
    row.operator('dawn_ink.grid',text='重测占高',icon='FILE_REFRESH').height=s.pixel_height
    fx=screenink._effect(s.id_data.compositing_node_group)
    if not fx or not fx.node_tree or not fx.node_tree.nodes.get(KEY):
        box.label(text='点上方档位启用实时调节',icon='INFO')
    box.label(text='越低越接近老式 2D 游戏 • 按 F12 看全图')
    from . import spritesheet
    spritesheet.draw(l,s)
    return box
