# SPDX-License-Identifier: GPL-3.0-or-later
"""Preview existing expressions. No new keys, no edits to active animation."""
import bpy,json
from . import expressions,convert
# Each item is a preference list, a fallback morph family and a peak.
PRESETS={
 'REST': ('自然',[]),
 'SOFT': ('浅笑',[('にやり 口角上げ smile mouthsmile','SMILE',.75),('喜び 慈愛','SQUINT',.32)]),
 'WINK': ('单眼笑',[('ウィンク ウインク wink winkleft eyeblinkleft','WINK',1.),('ワ 口角上げ smile','SMILE',.65),('上 眉上','RISE',.18)]),
 'RIGHT': ('另一侧',[('ウィンク右 ウインク右 ウィンク２右 winkright eyeblinkright','',1.),('ワ 口角上げ','SMILE',.56)]),
 'LAUGH': ('开怀',[('笑い 眼笑 眯眼 まばたき','JOY',1.),('ワ ワ1','LAUGH',.74),('にこり 上','RISE',.25)]),
 'BLINK': ('闭眼',[('まばたき blink','BLINK',1.)]),
 'GASP': ('惊讶',[('びっくり 惊讶','WIDE',1.),('お お2 O','ROUND',.8),('上 抬眉','RISE',.57)]),
 'SING': ('轻唱',[('あ あ2 aa jawopen','OPEN',.79),('慈愛 喜び','SQUINT',.54),('にやり 口角上げ','SMILE',.4)]),
 'FOCUS': ('认真',[('真面目 怒り','FOCUS',.79),('じと目 ジト目','',.28)]),
 'BACK': ('还原表情',[])}
OPTIONS=[(k,name,'切换到'+name)for k,(name,_)in PRESETS.items()]
def channels(ob):
    return {b.name:tag for b,tag in expressions.recognized(ob)}
def recipe(ch,which):
    slots={}
    lookup={expressions.norm(n):n for n in ch}
    for choices,family,peak in PRESETS[which][1]:
        name=next((lookup[expressions.norm(q)]for q in choices.split()if expressions.norm(q)in lookup),None)
        if not name and family:
            name=next((k for k,v in ch.items()if v==family),None)
        if name:slots[name]=peak
    return slots
def reason(ob):
    key=expressions.source(ob)
    if not key:return '请选有相对形态键的角色网格'
    if not ob.is_editable or not ob.data.is_editable or not key.is_editable:return '关联数据不可写，请在原工程中调节'
    if ob.data.users>1 and any(obj!=ob and obj.type=='MESH' and obj.data==ob.data for obj in bpy.data.objects):
        return '多物体共用网格，预览请使用独立副本'
    if ob.show_only_shape_key:return '先关闭单独显示活动形态键'
    ad=key.animation_data
    if ad and (ad.action or ad.nla_tracks or ad.drivers):return '已有表情动画或驱动，脸影将随原动画更新'
    return ''
def can_use(ob):
    return bool(ob and ob.type=='MESH' and not reason(ob))

def update(ob,state,val):
    if not can_use(ob):return False
    k=expressions.source(ob)
    map_to=recipe(channels(ob),state.get('choice','REST'))
    val=max(0.,min(1.,val))
    tracked=json.loads(state.get('before','{}'))
    for name in tracked:
        b=k.key_blocks.get(name)
        if b and not b.mute and expressions.bucket(name):
            b.value=val*map_to.get(name,0.)
    state['factor']=val
    return True
def read_mix(state):
    return float(state.get('factor',0.))
def change_mix(state,val):
    if state.get('before') and state.get('choice','REST') not in {'REST','BACK'}:
        update(state.id_data,state,val)
class DAWNINK_PG_act(bpy.types.PropertyGroup):
    blend:bpy.props.FloatProperty(name='表情幅度',min=0.,max=1.,precision=2,
             get=read_mix,set=change_mix,options=set(),
             description='按现有形态键混合选中的表情。要做动画请直接在原形态键上打关键帧')
class DAWNINK_OT_pose(bpy.types.Operator):
    """在角色自己的形态键上试表情，保留开始试调前的取值"""
    bl_idname='dawn_ink.pose'
    bl_label='试表情'
    bl_options={'REGISTER','UNDO'}
    pose:bpy.props.EnumProperty(name='表情',items=OPTIONS)
    def execute(self,context):
        ob=context.active_object
        if context.mode!='OBJECT' or not convert.eligible(ob) or not ob.select_get():
            self.report({'WARNING'},'请在物体模式下选中角色网格')
            return {'CANCELLED'}
        if ob.dawn_ink_act.get('di_take'):
            self.report({'WARNING'},'请先退出十秒试镜')
            return {'CANCELLED'}
        msg=reason(ob)
        if msg:
            self.report({'WARNING'},msg)
            return {'CANCELLED'}
        k=expressions.source(ob)
        ch=channels(ob)
        state=ob.dawn_ink_act
        if self.pose=='BACK':
            if not state.get('before'):return {'CANCELLED'}
            for n,value in json.loads(state['before']).items():
                b=k.key_blocks.get(n)
                if b and expressions.bucket(n):b.value=value
            for name in ('before','factor','choice'):
                if name in state:del state[name]
            return {'FINISHED'}
        recipe_keys=recipe(ch,self.pose)
        if not ch or (self.pose!='REST' and not any(not k.key_blocks[name].mute for name in recipe_keys)):
            self.report({'WARNING'},'缺少对应形态键或已静音')
            return {'CANCELLED'}
        if not state.get('before'):
            state['before']=json.dumps({n:k.key_blocks[n].value for n in ch},ensure_ascii=False)
        state['choice']=self.pose
        update(ob,state,0. if self.pose=='REST' else 1.)
        return {'FINISHED'}

def _window(area,sp):
    """Return the drawing region and actual overlapping left/right UI widths."""
    r=next((a for a in area.regions if a.type=='WINDOW'),None)
    if not r or min(r.width,r.height)<36:return None,0,0
    l,rgt=0,0
    for a in area.regions:
        if a.type not in {'UI','TOOLS'} or a.width<4:continue
        if a.type=='UI' and not sp.show_region_ui:continue
        if a.type=='TOOLS' and not sp.show_region_toolbar:continue
        overlap=min(r.x+r.width,a.x+a.width)-max(r.x,a.x)
        if overlap<1:continue
        if a.x<=r.x:l=max(l,overlap)
        else:rgt=max(rgt,overlap)
    return r,l,rgt

def _frame_camera(area,sp,cam,settings):
    """Fit a camera border into the uncovered part of a 3D viewport."""
    import math
    r,l,rgt=_window(area,sp)
    if not r:return
    rv=sp.region_3d
    width=r.width-l-rgt
    if width<36:return
    aspect=settings.resolution_x*settings.pixel_aspect_x/max(1.,settings.resolution_y*settings.pixel_aspect_y)
    fit=cam.data.sensor_fit
    horiz=fit=='HORIZONTAL' or (fit=='AUTO' and aspect>=1.)
    span=min(width,r.height*aspect) if horiz else min(width/max(.001,aspect),r.height)
    zoom=max(.02,.94*span/max(r.width,r.height))
    rv.view_camera_zoom=50.*(2.*math.sqrt(zoom)-math.sqrt(2.))
    actual=.25*(math.sqrt(2.)+.02*rv.view_camera_zoom)**2
    rv.view_camera_offset=((rgt-l)/(4.*actual*r.width),0.)
    area.tag_redraw()

class DAWNINK_OT_frame(bpy.types.Operator):
    """切换本工程预设近景或全身摄影机，保持画幅比例"""
    bl_idname='dawn_ink.view_take'
    bl_label='切换景别'
    bl_options={'REGISTER','UNDO'}
    take:bpy.props.EnumProperty(items=[('CLOSE','近景','近景'),('BODY','全身','全身')])
    def execute(self,context):
        sc=context.scene
        ob=sc.get('_di_take_'+self.take)
        if not ob or ob.name not in sc.objects or ob.type!='CAMERA':return {'CANCELLED'}
        sc.camera=ob
        sc.render.resolution_x=int(ob['_di_width']);sc.render.resolution_y=int(ob['_di_height'])
        if context.area and context.area.type=='VIEW_3D':
            v=context.area.spaces.active
            v.camera=ob
            rv=v.region_3d
            rv.view_perspective='CAMERA'
            _frame_camera(context.area,v,ob,sc.render)
        return {'FINISHED'}
class DAWNINK_OT_pair(bpy.types.Operator):
    """按两个视口当前的宽高和侧栏位置，重新居中近景和全身，打开场景灯光与视口合成"""
    bl_idname='dawn_ink.frame_pair'
    bl_label='适配双视图'
    def execute(self,context):
        import math
        sc=context.scene
        hints=sc.get('_di_pair')
        screen=context.screen
        if not screen or not hints or not sc.get('_di_take_CLOSE'):return {'CANCELLED'}
        panes=sorted((area for area in screen.areas if area.type=='VIEW_3D'),key=lambda area:area.x)
        if len(panes)!=2 or panes[0].x==panes[1].x:
            self.report({'WARNING'},'请先切换到双视图工作区')
            return {'CANCELLED'}
        frames=[]
        for i,area in enumerate(panes):
            sp=area.spaces.active
            if not sp.region_3d or sp.region_quadviews or sp.local_view:
                self.report({'WARNING'},'请先退出四视图和局部视图')
                return {'CANCELLED'}
            r,l,rgt=_window(area,sp)
            if not r:return {'CANCELLED'}
            visible=r.width-l-rgt
            if visible<120:
                self.report({'WARNING'},'视口太窄，请缩小侧栏或放大窗口')
                return {'CANCELLED'}
            try:
                x,y,z,span,lens,gate=map(float,hints[str(i)])
                if not all(math.isfinite(t)for t in (x,y,z,span,lens,gate)) or min(span,lens,gate)<=0:return {'CANCELLED'}
            except (TypeError,KeyError,ValueError,IndexError):return {'CANCELLED'}
            span*=max(1.,gate*r.height/visible)
            center=(x+span*(rgt-l)/(2.*r.height),y,z)
            scale=max(r.width,r.height)/r.height
            frames.append((area,sp,lens,center,span*scale*lens/72.))
        for area,sp,lens,center,distance in frames:
            sp.lens=lens
            rv=sp.region_3d
            rv.view_perspective='PERSP'
            rv.view_rotation=sc['_di_take_CLOSE'].matrix_world.to_quaternion()
            rv.view_location=center
            rv.view_distance=distance
            sp.overlay.show_overlays=False;sp.show_gizmo=False
            sp.shading.use_scene_lights_render=True;sp.shading.use_scene_world_render=True
            sp.shading.use_compositor='ALWAYS';sp.shading.type='RENDERED'
            area.tag_redraw()
        return {'FINISHED'}

classes=(DAWNINK_PG_act,DAWNINK_OT_pose,DAWNINK_OT_frame,DAWNINK_OT_pair)
