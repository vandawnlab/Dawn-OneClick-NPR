# SPDX-License-Identifier: GPL-3.0-or-later
"""Artist settings only. Never reassign a slot or replace an image on preset selection."""
import bpy
OPTIONS=[('NEUTRAL','基础','复原本组画风参数'),('BREEZE','晴空','清透虹膜、暖色软边、轻薄布料和细轮廓'),
         ('ORBIT','星轨','轮廓清晰的脸影、发束断光与分层金属亮面'),('COMIC','美漫分色','人物干净分色，环境可选网点'),
         ('PIXEL','复古像素','低分辨率与颜色量化'),('HYBRID','半写实 NPR','原材质反射、透光和风格化色阶')]
BREEZE=dict(bands='2',palette='NATURAL',shadow=.89,softness=.077,threshold=.20,
    ink=.102,ink_color=(.083,.036,.063),face_depth=.84,face_tint=(.94,.65,.60),sdf_soft=.036,sdf_offset=-.009,
    bangs_strength=.62,bangs_height=.44,bangs_feather=.06,bangs_lift=.41,bangs_tint=(.91,.60,.60),
    eye_depth=.43,hair_sheen=1.66,hair_aniso=.88,hair_width=.155,hair_line=.38,
    hair_tint=(1.,.91,.72),hair_break=.28,metal_steps=.36,spec=.61,rim=.74,smoothing=.61,
    screen_width=1,screen_opacity=.68,screen_threshold=.009,stability=.64,map_relief=.51)
ORBIT=dict(bands='3',palette='NATURAL',shadow=1.055,softness=.04,threshold=.30,
    ink=.157,ink_color=(.034,.016,.07),face_depth=.93,face_tint=(.91,.642,.62),sdf_soft=.014,sdf_offset=.012,
    bangs_strength=.81,bangs_height=.38,bangs_feather=.044,bangs_lift=.43,bangs_tint=(.75,.419,.472),
    eye_depth=.71,hair_sheen=1.94,hair_aniso=.94,hair_width=.093,hair_line=.31,
    hair_tint=(.77,.85,1.),hair_break=.76,metal_steps=.79,spec=.83,rim=.9,smoothing=.47,
    screen_width=2,screen_opacity=.69,screen_threshold=.017,stability=.47,map_relief=.70)
COMIC=dict(ORBIT,bands='2',ink=.235,shadow=1.17,screen_width=3,screen_opacity=.97,
           screen_threshold=.013,ink_color=(.008,.004,.026),face_depth=.91,softness=.015,
           rim=1.42,rim_span=.32,rim_tint=(.85,.89,1.),hair_break=.32,paper_strength=.78,dot_scale=126.,hatching=False,cadence='2')
HYBRID=dict(ORBIT,bands='3',palette='COOL',shadow=.825,softness=.155,threshold=.22,
    ink=.077,ink_color=(.063,.027,.056),face_depth=1.01,face_tint=(.902,.626,.63),
    sdf_soft=.03,sdf_offset=-.012,smoothing=.56,hair_sheen=1.06,hair_width=.14,
    physical=.74,face_physical=.12,hair_break=.28,hair_aniso=.89,spec=.475,rim=.63,metal_steps=.24,screen_width=1,
    screen_opacity=.46,screen_threshold=.019,stability=.53,bangs_feather=.059)
PIXEL=dict(ORBIT,bands='2',ink=.17,shadow=1.08,screen_width=4,screen_opacity=.91,
           pixel_grid='BLOCK',pixel_size=4,pixel_levels=10,pixel_lines=.88,softness=.011,sdf_soft=.009,stability=.22)
STYLES={'BREEZE':BREEZE,'ORBIT':ORBIT,'COMIC':COMIC,'HYBRID':HYBRID,'PIXEL':PIXEL}
class DAWNINK_OT_look(bpy.types.Operator):
    """载入画风参数，再点一键更新。保留自选 SDF、主光、投影源、内置样本和材质分类"""
    bl_idname='dawn_ink.look'
    bl_label='人物画风'
    bl_options={'REGISTER','UNDO'}
    style:bpy.props.EnumProperty(items=OPTIONS,name='画风')
    def execute(self,context):
        s=context.scene.dawn_ink
        for k in set().union(*STYLES.values()):s.property_unset(k)
        s.medium=self.style if self.style in {'COMIC','HYBRID','PIXEL'} else 'CEL'
        s.pixel_mode=s.medium=='PIXEL'
        for k,v in STYLES.get(self.style,{}).items():setattr(s,k,v)
        self.report({'INFO'},'参数已载入，点击「套用画风」更新材质和全图合成')
        return {'FINISHED'}

class DAWNINK_OT_finish(bpy.types.Operator):
    """更新当前范围的材质，同时更新当前视图层的屏幕线与像素化，按 F12 查看"""
    bl_idname='dawn_ink.finish'
    bl_label='套用画风 · 材质与全图合成'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        return bpy.ops.dawn_ink.apply.poll()
    def execute(self,context):
        from .workflow import drain
        return drain(finish_steps(self,context))

def finish_steps(self,context):
        from .operators import change_steps
        from . import screenink
        result=yield from change_steps(self,context)
        if result!={'FINISHED'}:return result
        yield .94,'合成轮廓与画面'
        try:
            if context.scene.dawn_ink.pixel_mode and context.scene.dawn_ink.pixel_grid=='SPRITE':
                from . import sprite
                sprite.measure(context,context.scene.dawn_ink)
            screenink._update(context)
        except Exception as exc:
            self.report({'WARNING'},'材质已更新，未完成全图合成 · '+str(exc))
            return {'FINISHED'}
        self.report({'INFO'},'画风已应用，按 F12 查看。还原时单独移除全图合成')
        return {'FINISHED'}

class DAWNINK_OT_quick_style(bpy.types.Operator):
    """载入所选预设并立刻执行套用画风，更新材质与当前视图层的合成"""
    bl_idname='dawn_ink.quick_style'
    bl_label='选中并套用画风'
    bl_options={'REGISTER','UNDO'}
    style:bpy.props.EnumProperty(items=OPTIONS,name='画风')
    @classmethod
    def poll(cls,context):
        return bpy.ops.dawn_ink.apply.poll()
    def execute(self,context):
        s=context.scene.dawn_ink
        keys=set().union(*STYLES.values())|{'medium','pixel_mode'}
        previous={}
        for k in keys:
            if s.is_property_set(k):
                v=getattr(s,k)
                previous[k]=v if isinstance(v,(str,bool,int,float)) else tuple(v)
        result={'CANCELLED'}
        try:
            if bpy.ops.dawn_ink.look(style=self.style)=={'FINISHED'}:
                result=bpy.ops.dawn_ink.finish()
        except RuntimeError as exc:
            self.report({'WARNING'},str(exc))
        finally:
            if result!={'FINISHED'}:
                for k in keys:
                    if k in previous:setattr(s,k,previous[k])
                    else:s.property_unset(k)
        return result
