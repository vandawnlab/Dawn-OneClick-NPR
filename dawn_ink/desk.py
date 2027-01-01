# SPDX-License-Identifier: GPL-3.0-or-later
"""Compact production controls. The sliders edit lamps or native live sockets."""
import math
import bpy
from . import studio,tune,bank,brush,sdf2,sunlink,operators,cast,convert,normals

def yaw_get(s):
    lamp=sunlink.resolve(s)
    return float(lamp.rotation_euler.z) if lamp else 0.

def yaw_set(s,val):
    lamp=sunlink.resolve(s)
    if lamp and lamp.is_editable and lamp.rotation_mode=='XYZ':lamp.rotation_euler.z=val

def power(prop,maximum,title):
    def get(s):
        lamp=getattr(s,prop)
        return float(lamp.data.energy) if sunlink.is_light(lamp) else 0.
    def set_value(s,value):
        lamp=getattr(s,prop)
        if sunlink.is_light(lamp) and lamp.data.is_editable:lamp.data.energy=value
    return bpy.props.FloatProperty(name=title,get=get,set=set_value,min=0.,max=1000000.,soft_min=0.,soft_max=maximum,precision=2,options=set())

fields={
    'page':bpy.props.EnumProperty(name='工作区',items=[('LOOK','画风','材质与场景'),('STUDIO','布光','四灯与特写实时控制'),
          ('FACE','脸影','专属 SDF 和刘海投影'),('HAIR','发丝','发束、透眉、眼神光和轮廓'),('BANK','档案','按模型和服装匹配'),
          ('CAST','批量','多人同步和文件夹队列'),('ACT','演出','试表情和实时调光'),('ALLOY','金属','分区金属与反射带'),('PEN','蜡笔','相机轮廓和贴面手绘'),('MINI','小人','从角色网格一键生成三种立体小人'),('INKAI','AI 小人','先制图再映射到立体小人'),('SLOT','材质','按槽编辑光影和描线')],default='LOOK'),
    'light_details':bpy.props.BoolProperty(name='绑定灯具与颜色',default=False),
    'studio_yaw':bpy.props.FloatProperty(name='主光方位',get=yaw_get,set=yaw_set,subtype='ANGLE',unit='ROTATION',
        min=-1000.,max=1000.,soft_min=-math.pi*2/3,soft_max=math.pi*2/3,precision=1,options=set()),
    'studio_fill':power('light_fill',2.3,'补光强度'),
    'studio_rim':power('light_rim',4.5,'轮廓光强度'),
    'studio_local':power('light_local',7.5,'局部光强度'),
}

def live_values(ob):
    result={}
    for _,_,node,keys in tune.nodes(ob):
        for key,sock in zip(keys,node.inputs):result.setdefault(key,sock)
    return result

def row_live(layout,values,key,s=None,label=None):
    socket=values.get(key)
    if socket is not None:
        row=layout.row()
        row.enabled=not socket.is_linked
        row.prop(socket,'default_value',text=label or socket.name,slider=True)
    elif s is not None:
        layout.prop(s,key,text=label or tune.DEFS[key][0],slider=True)

def commit(layout,full=False):
    row=layout.row(align=True)
    row.operator('dawn_ink.tune',text='记入面板',icon='CHECKMARK').action='KEEP'
    row.operator('dawn_ink.tune',text='复位试调',icon='LOOP_BACK').action='RESET'
    row=layout.row()
    row.scale_y=1.24
    row.operator('dawn_ink.finish' if full else 'dawn_ink.apply',text='套用画风和全图描边' if full else '更新所选材质',icon='SHADING_RENDERED')

def section(layout,title,icon):
    b=layout.box()
    b.label(text=title,icon=icon)
    col=b.column(align=True)
    col.scale_y=1.12
    return col

def studio_view(layout,context,ob,s):
    lamps=studio.lamps(s)
    sun=lamps['sun_target']
    row=layout.row(align=True)
    row.prop(s,'lighting',text='')
    row.operator('dawn_ink.studio',text='补全四灯',icon='LIGHT_SUN')
    if s.lighting!='MULTI':
        layout.label(text='补全四灯后更新材质，开始独立调光',icon='INFO')
    elif studio.validate(s):layout.label(text=studio.validate(s),icon='ERROR')
    elif ob and ob.type=='MESH':
        live=next((n.id_data.nodes.get('DI Studio 05') for kind,_,n,_ in tune.nodes(ob) if kind in {'FACE','HAIR'}),None)
        target=live.node_tree if live else None
        if not target or any((o!=studio.sunlink.binding(target,prop)) or (o and o.data.type!=target.get('_di_type_'+prop)) for prop,o in lamps.items()):
            layout.label(text='灯具绑定已变更，请更新所选材质',icon='ERROR')
    col=section(layout,'灯光  /  实时','LIGHT')
    if sun:
        if sun.data.type=='SUN' and sun.rotation_mode=='XYZ':
            row=col.row()
            row.enabled=sun.is_editable
            row.prop(s,'studio_yaw',slider=True)
        else:col.prop(sun,'location' if sunlink.positional(sun) else 'rotation_euler')
    for name,key in [('light_fill','studio_fill'),('light_rim','studio_rim'),('light_local','studio_local')]:
        lamp=lamps[name]
        if not lamp:continue
        row=col.split(factor=.77,align=True)
        row.enabled=lamp.data.is_editable
        row.prop(s,key,slider=True)
        row.prop(lamp.data,'color',text='')
    sockets=live_values(ob)
    if sockets:
        col=section(layout,'脸影  /  SDF 2.0' if brush.target(ob) and brush.target(ob).get('_di_dual') else '脸部  /  实时','USER')
        for key,title in [('sdf_offset','脸影分界'),('bangs_strength','刘海投影'),('nose_power','鼻侧小影')]:
            row_live(col,sockets,key,label=title)
        col=section(layout,'头发  /  实时','CURVES')
        for key,title in [('hair_travel','光带偏移'),('hair_sheen','光带亮度'),('hair_form','发顶平滑')]:
            row_live(col,sockets,key,label=title)
    layout.prop(s,'light_details',icon='TRIA_DOWN' if s.light_details else 'TRIA_RIGHT',emboss=False)
    if s.light_details:
        for prop,title in studio.ROLES:
            box=layout.box()
            box.prop(s,prop,text=title)
            lamp=lamps[prop]
            if not lamp:continue
            row=box.row(align=True)
            row.prop(lamp.data,'energy',text='能量')
            row.prop(lamp.data,'color',text='')
            row.prop(lamp,'hide_render',text='')
            if lamp.data.type!='SUN':box.prop(lamp,'location',text='位置')
            if lamp.data.type!='POINT':
                if lamp.rotation_mode=='QUATERNION':box.prop(lamp,'rotation_quaternion',text='朝向')
                elif lamp.rotation_mode=='AXIS_ANGLE':box.prop(lamp,'rotation_axis_angle',text='朝向')
                else:box.prop(lamp,'rotation_euler',text='朝向')
    commit(layout)

class DAWNINK_OT_refit(bpy.types.Operator):
    """仅更新当前角色的 SDF，保留实时输入和已经确认的笔触。材质与头部节点一并更新"""
    bl_idname='dawn_ink.refit'
    bl_label='重算当前角色'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        o=context.active_object
        return bool(context.mode=='OBJECT' and convert.eligible(o) and o.select_get())
    def execute(self,context):
        ob=context.active_object
        s=context.scene.dawn_ink
        old=(s.scope,s.category,s.use_template)
        settings=bank.values(s)
        success=False
        try:
            s.scope='ALL';s.category='AUTO';s.use_template=False
            s.sdf_mode='FIT';s.mmd_face=True
            tune.copy_to_settings(ob,s)
            with context.temp_override(selected_objects=[ob],selected_editable_objects=[ob]):
                if not any(item.role=='FACE' for item in convert.collect(context)[0]):
                    self.report({'WARNING'},'没有识别到脸部材质，请先指定主脸槽')
                    return {'CANCELLED'}
                status=operators.execute_change(self,context)
                success=status=={'FINISHED'}
                return status
        finally:
            if not success:bank.apply_options(s,settings)
            s.scope,s.category,s.use_template=old
classes=(DAWNINK_OT_refit,)

def face_view(layout,context,ob,s):
    img=brush.target(ob)
    box=layout.box()
    box.prop(s,'sdf_mode',text='')
    box.prop(s,'sdf_front',text='正面')
    if s.sdf_mode=='FIT':
        box.prop(s,'sdf_dual')
        if s.sdf_dual:
            box.prop(s,'sdf_steps',text='单侧采样')
            box.prop(s,'sdf_shape',slider=True)
            box.prop(s,'face_act')
            if s.face_act:
                values=live_values(ob)
                for k in ('act_strength','act_eye','act_lip'):row_live(box,values,k,s)
                if 'act_strength' not in values:box.label(text='请重算角色。未识别表情时保留中性脸')
        row=box.row()
        row.scale_y=1.3
        row.operator('dawn_ink.refit',icon='FILE_REFRESH')
        if img and img.get('_di_dual'):
            box.label(text='%d × 2 个角度  /  %d 笔触点'%(img.get('_di_steps',0),len(sdf2.strokes(img))),icon='CHECKMARK')
            box.label(text='R 左光   G 右光   B 深度参考')
    if s.sdf_mode in {'PROJECT','MAP'}:
        box.template_ID(s,'sdf_image',open='image.open')
        box.prop(s,'sdf_rg')
    row=box.row(align=True)
    row.operator('dawn_ink.export_sdf',text='导出图',icon='EXPORT')
    row.operator('dawn_ink.import_sdf',text='导入图',icon='IMPORT')
    if img and img.get('_di_dual') and s.sdf_mode=='FIT':
        col=section(layout,'直接修订  /  画在角色脸上','BRUSH_DATA')
        col.row(align=True).prop(s,'brush_channel',expand=True)
        col.prop(s,'brush_radius',slider=True)
        col.prop(s,'brush_power',slider=True)
        col.prop(s,'brush_erase')
        row=col.row(align=True)
        row.operator('dawn_ink.paint_face',text='开始绘制',icon='GREASEPENCIL')
        row.operator('dawn_ink.sdf_stamp',text='清空手修',icon='LOOP_BACK').clear=True
        col.label(text='左键绘制   Ctrl 反向   Shift 擦除')
        col.label(text='回车保存   Esc 放弃')
    live=live_values(ob)
    col=section(layout,'明暗分界与独立投影','LIGHT_SUN')
    for k in ('sdf_offset','sdf_soft','sdf_y','nose_power','bangs_strength','bangs_height'):row_live(col,live,k,s)
    col.prop(s,'bangs')
    if s.bangs:
        col.prop(s,'bangs_lift',slider=True)
        col.prop(s,'bangs_feather',slider=True)
        col.prop(s,'bangs_tint')
        col.prop(s,'bangs_object')
        col.prop(s,'bangs_group')
    commit(layout)

def hair_view(layout,context,ob,s):
    from . import reflow
    reflow.draw(section(layout,'原画高光追踪','LIGHT_SUN'),ob,live_values(ob),s)
    live=live_values(ob)
    col=section(layout,'发束光带','CURVES')
    col.prop(s,'hair_v2')
    col.prop(s,'hair_axis',text='')
    if s.hair_v2:
        col.prop(s,'pen_enable')
        if s.pen_enable:
            col.row(align=True).prop(s,'pen_style',expand=True)
            for k in ('pen_mix','pen_shift','pen_slant','pen_flecks'):row_live(col,live,k,s)
    for k in ('hair_form','hair_sheen','hair_travel','hair_follow','hair_width','hair_break','hair_echo','hair_aniso','hair_relief','hair_tip'):
        if s.hair_v2 or k in {'hair_form','hair_sheen','hair_width','hair_break','hair_aniso'}:row_live(col,live,k,s)
    row_live(col,live,'hair_ink',s)
    col.prop(s,'hair_tint')
    col.prop(s,'hair_tip_tint')
    col.template_ID(s,'hair_image',open='image.open')
    row_live(col,live,'hair_paint',s)
    col.prop(s,'hair_reverse')
    col=section(layout,'眉睫与眼神光','HIDE_OFF')
    col.prop(s,'brow_enable')
    if s.brow_enable:
        for k in ('brow_visibility','eye_visibility'):row_live(col,live,k,s)
        if 'brow_visibility' not in live:col.label(text='需同网格眉睫材质，启用后更新材质')
    for k in ('iris_rim','iris_gradient','eye_glint'):row_live(col,live,k,s)
    col=section(layout,'屏幕描边','MOD_LINEART')
    col.prop(s,'stable_alpha')
    if s.stable_alpha:col.prop(s,'strand_cut',slider=True)
    col.label(text='透明处理在重新应用材质时更新')
    col.prop(s,'line_support')
    col.prop(s,'screen_width')
    col.prop(s,'screen_opacity',slider=True)
    col.prop(s,'ink_color')
    if s.medium=='PIXEL':col.label(text='像素风保留固定宽度')
    else:
        col.prop(s,'screen_adapt')
        if s.screen_adapt:
            col.prop(s,'ink_near')
            col.prop(s,'ink_far')
            col.prop(s,'ink_fade',slider=True)
    col.operator('dawn_ink.screen_apply',text='更新全图描边')
    commit(layout)

def archive_view(layout,context,ob,s):
    box=layout.box()
    box.label(text='角色档案  /  外观与服装',icon='ASSET_MANAGER')
    box.prop(s,'profile_folder',text='')
    if not s.profile_folder:box.label(text='默认存入用户配置的 DawnInk / Characters')
    row=box.row(align=True)
    row.operator('dawn_ink.profile',text='刷新',icon='FILE_REFRESH').action='REFRESH'
    row.operator('dawn_ink.profile',text='识别当前角色',icon='VIEWZOOM').action='FIND'
    if s.library_rows:
        box.template_list('UI_UL_list','di05_records',s,'library_rows',s,'library_index',rows=4)
        item=bank.selected(s)
        if item:box.label(text=item.file,icon='FILE_TEXT')
        box.operator('dawn_ink.profile',text='将所选档案套给当前角色',icon='IMPORT').action='LOAD'
    box.operator('dawn_ink.profile',text='自动匹配所选角色',icon='CHECKMARK').action='MATCH'
    col=section(layout,'保存当前角色','BOOKMARKS')
    if ob:col.label(text=ob.name,icon='OBJECT_DATA')
    col.prop(s,'profile_name')
    col.prop(s,'profile_costume')
    col.operator('dawn_ink.profile',text='另存为新档案',icon='EXPORT').action='SAVE'
    layout.label(text='收录材质分类、实时值、SDF 笔触和遮罩')
    layout.label(text='保留现场灯光，相同网格多份档案可手选')

def cast_view(layout,context,ob,s):
    col=section(layout,'角色联调  /  选中网格','GROUP')
    if ob:col.label(text='取值  ·  '+ob.name)
    col.prop(s,'cast_part',text='')
    col.operator('dawn_ink.sync_cast',text='同步到其他选中角色',icon='LINKED')
    for actor in (o for o in context.selected_objects if convert.eligible(o)):
        live=live_values(actor)
        if not live:continue
        box=layout.box()
        box.label(text=actor.name,icon='USER' if ob==actor else 'OBJECT_DATA')
        face_color=next(cast.tint_nodes(actor),None)
        if face_color is not None:box.prop(face_color,'default_value',text='主脸影色')
        fields={'METAL':('foil_power','foil_band'),'HAIR':('hair_sheen','hair_travel'),'FACE':('sdf_offset','bangs_strength'),
                'BROW':('brow_visibility','eye_visibility'),'EYE':('eye_glint','iris_gradient'),
                'ALL':('sdf_offset','bangs_strength','hair_sheen','eye_glint')}
        for k in fields.get(s.cast_part,()):row_live(box,live,k)
    col=section(layout,'后台文件夹队列','FILE_FOLDER')
    col.prop(s,'batch_folder')
    col.prop(s,'batch_target')
    col.prop(s,'batch_kind')
    col.prop(s,'batch_look')
    col.prop(s,'batch_size')
    for key in ('batch_match','batch_recursive','batch_multi','batch_portrait','batch_save'):col.prop(s,key)
    if s.batch_kind!='BLEND':col.label(text='PMX 需要安装 MMD Tools')
    if s.batch_match:col.label(text='自动读取「档案」页选择的角色库')
    if cast.ACTIVE:col.operator('dawn_ink.batch',text='结束当前文件后停止',icon='PAUSE').cancel_job=True
    else:col.operator('dawn_ink.batch',text='生成预览和报告',icon='RENDER_STILL')
    if cast.STATUS:col.label(text=cast.STATUS,icon='INFO')
    if s.batch_last:
        col.prop(s,'batch_last',text='输出')
        col.operator('wm.path_open',text='打开结果目录',icon='FILE_FOLDER').filepath=s.batch_last


def metal_view(layout,context,ob,s):
    from . import alloy
    box=section(layout,'按角色调节','SHADING_RENDERED')
    box.prop(s,'foil_zones')
    live=live_values(ob)
    if s.foil_zones:
        for k in alloy.KEYS:row_live(box,live,k,s)
        if not live.get('foil_power'):box.label(text='启用分区后先更新所选材质')
        if convert.eligible(ob) and ob.material_slots:
            col=section(layout,'当前材质槽','MATERIAL')
            mat=ob.active_material
            slots=alloy.units(mat)
            label=alloy.slot_name(ob,ob.active_material_index) if slots else '选择衣饰与金属材质'
            col.menu('DAWNINK_MT_zones',text=label,icon='MATERIAL')
            if slots:
                mode,img,pow=alloy.settings(mat)
                txt=alloy.NAMES.get(mode,'未识别')
                if mode=='AUTO':txt+=' · '+alloy.NAMES[alloy.default(mat.get(convert.ROLE))]
                col.label(text='当前  '+txt,icon='CHECKMARK')
                col.prop(slots[0].inputs[alloy.POWER],'default_value',text='此槽反光',slider=True)
                col.prop(s,'zone_choice',text='')
                if s.zone_choice=='MAP':
                    col.template_ID(s,'zone_map',open='image.open')
                    col.label(text='R 金  /  G 银  /  B 铁  /  黑色保留底色')
                    if s.zone_map and s.zone_map.colorspace_settings.name!='Non-Color':
                        col.label(text='推荐分区图使用非彩色数据',icon='INFO')
                col.operator('dawn_ink.zone',icon='CHECKMARK')
            else:col.label(text='选择金属、饰品、衣料、书或宝石材质')
    commit(layout)

def acting_view(layout,context,ob,s):
    from . import acting
    live=live_values(ob)
    from . import rehearsal
    audition=rehearsal.draw(layout,context,ob,s)
    if audition:
        group=section(layout,'实时表情','USER')
        values=[0.,0.,0.]
        for key in ob.data.shape_keys.key_blocks:
            if key.mute or key.value<=0.:continue
            bucket=acting.expressions.bucket(key.name)
            if bucket in ('WINK','JOY','BLINK','SQUINT','WIDE'):idx=0
            elif bucket in ('SMILE','LAUGH','OPEN','ROUND'):idx=1
            elif bucket in ('RISE','FOCUS','SAD'):idx=2
            else:continue
            values[idx]=max(values[idx],min(1.,key.value))
        for label,value in zip(('眼部','口型','眉部'),values):
            group.progress(factor=value,type='BAR',text=label+'    %d%%'%round(value*100))
    else:
        group=section(layout,'角色表情','USER')
        reason=acting.reason(ob)
        if not reason and context.mode=='OBJECT' and ob.select_get():
            state=ob.dawn_ink_act
            all_keys=acting.channels(ob)
            progress=state.get('di_mood') or state.get('choice','REST')
            for row_keys in [('REST','SOFT','FOCUS'),('WINK','RIGHT','BLINK'),('LAUGH','GASP','SING')]:
                r=group.row(align=True)
                for k in row_keys:
                    a=r.row(align=True)
                    a.enabled=bool(all_keys) if k=='REST' else bool(acting.recipe(all_keys,k))
                    a.operator('dawn_ink.pose',text=acting.PRESETS[k][0],depress=progress==k).pose=k
            row=group.row();row.enabled=progress!='REST'
            row.prop(state,'blend',slider=True)
            row=group.row()
            row.enabled=bool(state.get('before'))
            row.operator('dawn_ink.pose',text='还原表情',icon='LOOP_BACK').pose='BACK'
        else:group.label(text=reason or '请在物体模式选中网格',icon='INFO')
    col=section(layout,'主光与脸影','LIGHT_SUN')
    sun=sunlink.resolve(s)
    if sun and sun.data.type=='SUN' and sun.rotation_mode=='XYZ':
        slider=col.row()
        slider.enabled=not (audition and ob.dawn_ink_act.get('di_sun'))
        slider.prop(s,'studio_yaw',slider=True)
    elif sun:
        col.prop(sun,'location' if sunlink.positional(sun) else 'rotation_euler')
    if 'act_strength' in live:row_live(col,live,'act_strength',label='表情 SDF 跟随')
    else:col.label(text='在脸影页启用表情 SDF 后重算')
    for k in ('sdf_offset','bangs_strength'):row_live(col,live,k)
    col=section(layout,'手绘发束','CURVES')
    if 'trace_mix' in live:
        for k in ('trace_mix','trace_span','trace_gain'):row_live(col,live,k)
    for k in ('pen_mix','hair_travel'):row_live(col,live,k)
    col=section(layout,'金属反光','MATERIAL')
    for k in ('foil_power','foil_band'):row_live(col,live,k)
    if context.scene.get('_di_take_CLOSE') and context.scene.get('_di_take_BODY'):
        r=layout.row(align=True)
        for key,title in [('CLOSE','近景'),('BODY','全身')]:
            r.operator('dawn_ink.view_take',text=title,icon='CAMERA_DATA').take=key
        if context.scene.get('_di_pair') and context.screen and sum(a.type=='VIEW_3D' for a in context.screen.areas)==2:
            layout.operator('dawn_ink.frame_pair',icon='VIEW_CAMERA')
    row=layout.row(align=True)
    row.operator('dawn_ink.tune',text='记入面板',icon='CHECKMARK').action='KEEP'
    row.operator('dawn_ink.tune',text='复位试调',icon='LOOP_BACK').action='RESET'

def draw(layout,context,s):
    rows=layout.column(align=True)
    if context.region.width<680:
        for keys in (('LOOK','STUDIO','FACE','HAIR'),('ACT','ALLOY','BANK','CAST'),('SLOT','PEN','MINI','INKAI')):
            row=rows.row(align=True)
            for k in keys:row.prop_enum(s,'page',k)
    else:rows.row(align=True).prop(s,'page',expand=True)
    layout.separator(factor=.45)
    if s.page=='LOOK':return False
    if s.page=='SLOT':
        from . import atelier
        atelier.draw(layout,context,context.active_object,s)
        return True
    if s.page=='INKAI':
        from . import aiui
        aiui.draw(layout,context)
        return True
    if s.page=='MINI':
        from . import miniui
        miniui.draw(layout,context,context.active_object,s)
        return True
    if s.page=='PEN':
        from . import pencilui
        pencilui.draw(layout,context,context.active_object,s)
        return True
    fn={'ACT':acting_view,'ALLOY':metal_view,'STUDIO':studio_view,'FACE':face_view,'HAIR':hair_view,'BANK':archive_view,'CAST':cast_view}[s.page]
    fn(layout,context,context.active_object,s)
    if s.page in {'FACE','HAIR','ACT'}:
        from . import speed
        speed.draw(layout,context.active_object)
    return True
