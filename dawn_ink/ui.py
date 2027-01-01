# SPDX-License-Identifier: GPL-3.0-or-later
import bpy
from . import convert, profiles, sunlink, tune, overlays

class DAWNINK_PT_panel(bpy.types.Panel):
    bl_label='Dawn的一键三渲二   0.11.0'
    bl_idname='DAWNINK_PT_panel'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category='Dawn的一键三渲二'

    def draw(self,context):
        l=self.layout
        s=context.scene.dawn_ink
        l.use_property_decorate=False
        from . import desk,review,workflow
        if workflow.draw(l):return
        if s.page in {'LOOK','MINI'} or context.scene.get(review.KEY):review.draw(context,l)
        if desk.draw(l,context,s):return
        l.operator('dawn_ink.import_glb',icon='IMPORT')
        style_op='dawn_ink.quick_style' if s.quick_apply else 'dawn_ink.look'
        row=l.row(align=True)
        for style,title in [('CEL','二次元'),('COMIC','美漫'),('PIXEL','像素'),('HYBRID','半写实')]:
            row.operator(style_op,text=title,depress=s.medium==style).style='BREEZE' if style=='CEL' else style
        if s.medium=='CEL':
            row=l.row(align=True)
            for style,title in [('NEUTRAL','基础'),('BREEZE','晴空'),('ORBIT','星轨')]:
                row.operator(style_op,text=title).style=style
        elif s.medium=='COMIC':
            l.label(text='人物干净分色 · 无排线和网点',icon='CHECKMARK')
            l.prop(s,'env_print')
            if s.env_print:
                l.prop(s,'paper_strength',slider=True,text='环境墨量')
                l.prop(s,'dot_scale',slider=True,text='环境纹理密度')
                l.prop(s,'hatching')
        elif s.medium=='HYBRID':
            l.prop(s,'physical',slider=True)
            l.prop(s,'face_physical',slider=True)
            l.prop(s,'center_guard')
            l.prop(s,'saturation',slider=True)
            l.prop(s,'physical_controls',icon='TRIA_DOWN' if s.physical_controls else 'TRIA_RIGHT',emboss=False)
            if s.physical_controls:
                for v in ('mmd_rough','mmd_metal','mmd_scatter','mmd_sss_scale'):l.prop(s,v,slider=True)
                l.label(text='已有 BSDF 保留原参数',icon='MATERIAL')
            if not any(o.type=='LIGHT' and not o.hide_render for o in context.scene.objects):
                l.label(text='建议添加场景灯或使用环境光',icon='LIGHT')
        else:
            from . import sprite
            sprite.draw(l,s)
            l.prop(s,'pixel_palette')
            if s.pixel_levels>1 and (s.pixel_size>1 or s.pixel_grid=='SPRITE'):l.prop(s,'pixel_lines',slider=True)
            l.prop(s,'pixel_levels',text='明度色阶' if s.pixel_palette=='HSV' else '每通道色阶')
        l.prop(s,'quick_apply')
        ob=context.active_object
        trial=sunlink.resolve(s)
        show_test=bool(ob and ob.type=='MESH' and trial and not sunlink.positional(trial)
                and sunlink.current(ob.active_material)[0] and not sunlink.changed(ob.active_material,trial))
        if show_test:
            row=l.row(align=True)
            for side,label in [('LEFT','左 60°'),('FRONT','正面'),('RIGHT','右 60°')]:
                row.operator('dawn_ink.key_test',text=label).side=side
            back=row.row(align=True)
            back.enabled=s.trial_key==trial
            back.operator('dawn_ink.key_test',text='回原位').side='BACK'
        if s.trial_key and (s.trial_key!=trial or not show_test):
            l.operator('dawn_ink.key_test',text='恢复试灯 · '+s.trial_key.name,icon='LOOP_BACK').side='BACK'
        tune.draw(l,context,context.active_object,s)
        l.row().prop(s,'scope',expand=True)
        if s.scope=='ALL':
            l.prop(s,'auto_parts')
            if s.auto_parts:
                l.label(text='含同骨架或同父空物体下的可见部件',icon='LINKED')
        if s.category=='AUTO':
            l.prop(s,'smart_slots')
        if s.scope=='VISIBLE':
            l.label(text='包含未选中的可见网格',icon='INFO')
        ob=context.active_object
        if s.scope=='SLOT' and ob and ob.type=='MESH' and ob.material_slots:
            r=l.row(align=True)
            r.prop(ob,'active_material_index',text='当前槽')
            r.label(text=ob.material_slots[ob.active_material_index].name or '空槽')
        l.prop(s,'category',text='')
        if not context.mode=='OBJECT':
            l.label(text='请先切换到物体模式',icon='INFO')
        elif ob and ob.type=='MESH' and (ob.select_get() or s.scope=='VISIBLE'):
            cur=ob.active_material
            if convert.managed(cur):
                info=profiles.LOOKS.get(cur.get(convert.ROLE),profiles.LOOKS['GENERAL'])
                status='固定' if cur.get('_di_pinned') else '已应用'
                l.label(text=status+'   '+info.label,icon='CHECKMARK')
                l.label(text=cur.get('_di_mode','旧版材质 · 点击更新'),icon='NODETREE')
                if cur.get('_di_reason'):l.label(text=cur['_di_reason'],icon='INFO')
                from . import normals
                mod=normals.modifier(ob)
                if mod and mod.node_group.get('_di_tracking'):
                    g=mod.node_group
                    if g.get('_di_fit'):
                        l.label(text='专属 SDF · '+g['_di_fit'][:5]+'   /   '+g['_di_tracking'],icon='IMAGE_DATA')
                    else:l.label(text=g['_di_tracking']+' · '+g.get('_di_mode','脸部受光'),icon='INFO')
                    l.label(text='投影 · '+g.get('_di_fringe','未接入'),icon='LIGHT_SUN')
            elif cur:
                p,out,reason=convert.inspect(cur)
                if reason:
                    l.label(text='活动槽将跳过 · '+reason,icon='INFO')
                else:
                    if s.category=='AUTO':
                        l.label(text='点「检查选区」查看智能识别结果' if s.smart_slots else profiles.LOOKS[profiles.classify(ob,cur,p)].label,icon='MATERIAL')
                    l.label(text=convert.mode(cur),icon='NODETREE')
        elif s.scope!='VISIBLE':
            l.label(text='可选网格、骨架或部件的父空物体' if s.auto_parts and s.scope=='ALL' else '请选中网格物体',icon='INFO')
        if s.scope=='SLOT':
            l.label(text='指定分类后固定，自动可解除。',icon='PINNED')
            if s.category!='AUTO':
                from . import swatches
                l.prop(s,'use_template')
                if s.use_template or (ob and not ob.active_material):
                    l.label(text='样本 · '+swatches.NAMES[s.category],icon='MATERIAL')
        l.separator()
        row=l.row()
        row.scale_y=1.48
        row.operator('dawn_ink.finish',icon='SHADING_RENDERED')
        l.operator('dawn_ink.apply',text='仅更新材质',icon='MATERIAL')
        row=l.row(align=True)
        row.operator('dawn_ink.scan',icon='VIEWZOOM')
        row.operator('dawn_ink.view',icon='HIDE_OFF')
        l.operator('dawn_ink.restore',icon='LOOP_BACK')
        if bpy.ops.dawn_ink.screen_remove.poll():
            l.operator('dawn_ink.screen_remove',text='移除全图描边与像素化',icon='X')
        l.separator()
        l.row().prop(s,'bands',expand=True)
        l.row().prop(s,'lighting',expand=True)
        if s.lighting=='MULTI':
            l.prop_enum(s,'page','STUDIO',text='打开四灯调节面板',icon='LIGHT_SUN')
        if s.lighting=='SCENE':
            if context.scene.render.engine!='BLENDER_EEVEE':
                l.label(text='场景灯光模式仅限 EEVEE',icon='ERROR')
            l.prop(s,'gain',slider=True)
        l.prop(s,'palette',text='色调')
        l.prop(s,'sun_target')
        if not s.sun_target:l.prop(s,'auto_sun')
        key=sunlink.resolve(s)
        if key is None:
            if s.auto_sun and len(sunlink.candidates(s))>1:
                l.label(text='多个太阳灯，请指定主光',icon='INFO')
            elif any(sunlink.positional(o) for o in context.view_layer.objects):
                l.label(text='点光、面光和聚光灯可手选跟随',icon='LIGHT')
            l.label(text='套用时使用固定方向',icon='ORIENTATION_GLOBAL')
            if bpy.ops.dawn_ink.add_sun.poll():
                l.operator('dawn_ink.add_sun',icon='LIGHT_SUN')
        else:
            if not s.sun_target:l.label(text='自动 · '+key.name,icon='LIGHT_SUN')
            local=sunlink.positional(key)
            l.prop(s,'sun_controls',text='直接移动主光' if local else '直接旋转主光',icon='TRIA_DOWN' if s.sun_controls else 'TRIA_RIGHT',emboss=False)
            if s.sun_controls:
                row=l.column(align=True)
                row.enabled=key.is_editable
                if local:
                    row.prop(key,'location',text='灯光位置')
                    row.label(text='分色跟随灯心位置，不计算衰减和灯锥',icon='INFO')
                else:
                    rotation={'QUATERNION':'rotation_quaternion','AXIS_ANGLE':'rotation_axis_angle'}.get(key.rotation_mode,'rotation_euler')
                    row.prop(key,rotation,text='灯光旋转')
                    row.label(text='直接修改灯光物体，平移不改变方向',icon='INFO')
        if ob and ob.type=='MESH' and convert.managed(ob.active_material):
            live,old_key=sunlink.current(ob.active_material)
            if sunlink.changed(ob.active_material,key):
                l.label(text='主光已变更，请重新套用画风',icon='ERROR')
            elif key and live:l.label(text='已联动 · '+key.name,icon='CHECKMARK')
        l.prop(s,'stability',slider=True)
        for prop in ['threshold','shadow','softness','ink']:
            l.prop(s,prop,slider=True)
        box=l.box()
        box.prop(s,'portrait_controls',icon='TRIA_DOWN' if s.portrait_controls else 'TRIA_RIGHT',emboss=False)
        if s.portrait_controls:
            box.prop(s,'mmd_face')
            if s.mmd_face:
                box.prop(s,'sdf_mode')
                if s.sdf_mode=='FIT':box.prop(s,'sdf_dual')
                if s.sdf_mode in {'MAP','PROJECT'}:box.prop(s,'sdf_rg')
                box.prop(s,'sdf_front')
                box.prop(s,'face_depth',slider=True)
                box.prop(s,'face_tint')
                if s.sdf_mode=='PROXY':
                    box.prop(s,'face_edge',slider=True)
                    box.prop(s,'face_softness',slider=True)
                else:
                    if s.sdf_mode in {'MAP','PROJECT'}:
                        box.template_ID(s,'sdf_image',open='image.open')
                        box.label(text=('活动 UV' if s.sdf_mode=='MAP' else '头部正投影')+' · 建议非彩色图',icon='INFO')
                        if s.sdf_image and s.sdf_image.colorspace_settings.name!='Non-Color':
                            box.label(text='检查色彩空间，推荐 Non-Color',icon='ERROR')
                        if s.sdf_mode=='PROJECT':
                            box.prop(s,'sdf_y',slider=True)
                            box.operator('dawn_ink.import_sdf',icon='IMPORT')
                        box.prop(s,'sdf_reverse')
                    else:
                        box.prop(s,'sdf_y',slider=True)
                    box.prop(s,'sdf_mirror')
                    box.prop(s,'sdf_offset',slider=True)
                    box.prop(s,'sdf_soft',slider=True)
                if s.sdf_mode=='FIT':
                    box.label(text='套用时按各自脸型自动生成',icon='IMAGE_DATA')
                    row=box.row()
                    row.operator('dawn_ink.export_sdf',icon='EXPORT')
                    box.operator('dawn_ink.import_sdf',icon='IMPORT')
                box.prop(s,'nose_power',slider=True)
                box.prop(s,'nose_panel',icon='TRIA_DOWN' if s.nose_panel else 'TRIA_RIGHT',emboss=False)
                if s.nose_panel:
                    box.prop(s,'nose_scale',slider=True)
                    box.prop(s,'nose_y',slider=True)
                    box.prop(s,'nose_tint')
                box.prop(s,'bangs')
                if s.bangs:
                    if not s.bangs_object and not s.bangs_group:box.prop(s,'bangs_auto')
                    box.prop(s,'bangs_precision')
                    box.prop(s,'bangs_strength',slider=True)
                    box.prop(s,'bangs_height',slider=True)
                    box.prop(s,'bangs_tint')
                    box.prop(s,'bangs_controls',icon='TRIA_DOWN' if s.bangs_controls else 'TRIA_RIGHT',emboss=False)
                    if s.bangs_controls:
                        if s.bangs_auto and not s.bangs_object and not s.bangs_group:
                            box.prop(s,'bangs_span',slider=True)
                            box.prop(s,'bangs_reach',slider=True)
                        if not s.bangs_object and not s.bangs_group:box.prop(s,'bangs_rig')
                        box.prop(s,'bangs_object')
                        source=s.bangs_object or ob
                        if source and source.type=='MESH':
                            box.prop_search(s,'bangs_group',source,'vertex_groups')
                        else:box.prop(s,'bangs_group')
                        if s.bangs_group and source and not source.vertex_groups.get(s.bangs_group):
                            box.label(text='未找到所选投影顶点组',icon='ERROR')
                        for k in ['bangs_range','bangs_lift','bangs_feather']:
                            box.prop(s,k,slider=True)
                box.separator()
            for flag,fields in [
                ('eye_panel',('eye_depth','iris_gradient','iris_rim','eye_glint','glint_x','glint_y','glint_size','glint_tint','auto_eyes')),
                ('hair_panel',('hair_form','hair_axis','hair_tint','hair_paint','hair_break','hair_aniso','hair_sheen','hair_line','hair_width','smoothing','smooth_single','map_relief'))]:
                active=getattr(s,flag)
                box.prop(s,flag,icon='TRIA_DOWN' if active else 'TRIA_RIGHT',emboss=False)
                if active:
                    for k in fields:
                        box.prop(s,k,slider=True)
                        if k=='hair_paint':
                            box.template_ID(s,'hair_image',open='image.open')
                            if not s.hair_image:box.label(text='使用内置手绘遮罩')
                            box.prop(s,'hair_reverse')
            if s.scope!='SLOT':
                box.prop(s,'mmd_layers')
                layer=overlays.mod_for(ob) if ob and ob.type=='MESH' else None
                if layer and layer.node_group.get('_di_offset_slots'):
                    slots=layer.node_group['_di_offset_slots'].split()
                    box.label(text='重合层已分离 · '+str(len(slots))+' 个材质槽',icon='CHECKMARK')
        box=l.box()
        box.prop(s,'colors_panel',icon='TRIA_DOWN' if s.colors_panel else 'TRIA_RIGHT',emboss=False)
        if s.colors_panel:
            for k in ['bounce','bounce_color','fill_power','warm_key','cool_fill','rim','rim_tint','rim_span','rim_wrap']:
                box.prop(s,k,slider=True)
        box=l.box()
        box.prop(s,'advanced',icon='TRIA_DOWN' if s.advanced else 'TRIA_RIGHT',emboss=False)
        if s.advanced:
            if not key:
                box.prop(s,'direction',text='方向')
                box.operator('dawn_ink.sun',icon='LIGHT_SUN')
            box.prop(s,'ink_color')
            for prop in ['spec','metal_steps','glass_mix','fog']:
                box.prop(s,prop,slider=True)
            if s.fog:
                box.prop(s,'near')
                box.prop(s,'far')
                box.prop(s,'fog_color')
        l.prop(s,'screen_controls',icon='TRIA_DOWN' if s.screen_controls else 'TRIA_RIGHT',emboss=False)
        if s.screen_controls:
            from . import screenink
            screenink.draw(l,context)
        l.prop(s,'export_controls',icon='TRIA_DOWN' if s.export_controls else 'TRIA_RIGHT',emboss=False)
        if s.export_controls:
            l.row().prop(s,'cadence',expand=True)
            l.label(text='场景帧范围 · 每帧一张 PNG')
            l.operator('dawn_ink.cadence',icon='RENDER_ANIMATION')
        if s.scope!='SLOT':
            l.prop(s,'shell')
            if s.shell:
                l.prop(s,'shell_width')
                l.label(text='用于闭合不透明网格',icon='INFO')
            if bpy.ops.dawn_ink.clear_shell.poll():
                l.operator('dawn_ink.clear_shell',icon='X')
        l.label(text='套用后按 F12 查看全图。',icon='INFO')
