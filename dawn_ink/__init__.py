# SPDX-License-Identifier: GPL-3.0-or-later
"""Dawn Ink. No writes, callbacks or scene edits on registration."""
import bpy
from . import operators, ui, screenink, looks, cadence, tune, brush, studio, bank, cast, desk, alloy, acting, reflow, rehearsal, speed, traceguide, motion, sprite, spritesheet, pencilui, miniui, aiui

operators.DAWNINK_PG_settings.__annotations__.update(desk.fields)
operators.DAWNINK_PG_settings.__annotations__.update(rehearsal.fields)
operators.DAWNINK_PG_settings.__annotations__.update(sprite.fields)
operators.DAWNINK_PG_settings.__annotations__.update(pencilui.fields)
acting.DAWNINK_PG_act.__annotations__['scrub']=bpy.props.FloatProperty(
    name='试镜进度',min=0.,max=10.,precision=3,get=rehearsal.get_t,set=rehearsal.set_t,
    description='拖动时间，联动骨骼、眼神、表情和主光',options=set())
operators.DAWNINK_PG_settings.__annotations__['zone_choice']=bpy.props.EnumProperty(name='分区方式',items=alloy.CHOICES)
operators.DAWNINK_PG_settings.__annotations__['library_rows']=bpy.props.CollectionProperty(type=bank.DAWNINK_PG_profile)
classes = (bank.DAWNINK_PG_profile,*operators.classes,*bank.classes,*cast.classes,*desk.classes,*alloy.classes,*acting.classes,reflow.DAWNINK_OT_trace,rehearsal.DAWNINK_OT_take,speed.DAWNINK_OT_preview,*traceguide.classes,motion.DAWNINK_OT_motion,sprite.DAWNINK_OT_grid,spritesheet.DAWNINK_OT_sprite,*pencilui.classes,*miniui.classes,*aiui.classes,*brush.classes,*studio.classes,*screenink.classes,looks.DAWNINK_OT_look,looks.DAWNINK_OT_finish,looks.DAWNINK_OT_quick_style,cadence.DAWNINK_OT_cadence,tune.DAWNINK_OT_tune,ui.DAWNINK_PT_panel)

from . import formats,review,checkup,workflow,atelier
classes=tuple(classes)+formats.classes+review.classes+checkup.classes+workflow.classes+atelier.classes

def register():
    if hasattr(bpy.types.Scene, "dawn_ink") or hasattr(bpy.types.Object,"dawn_ink_act"):
        raise RuntimeError("Scene.dawn_ink already exists")
    done = []
    try:
        for cls in classes:
            bpy.utils.register_class(cls)
            done.append(cls)
        bpy.types.Object.dawn_ink_act=bpy.props.PointerProperty(type=acting.DAWNINK_PG_act)
        bpy.types.Scene.dawn_ink = bpy.props.PointerProperty(type=operators.DAWNINK_PG_settings)
        aiui.register()
        if workflow.reset not in bpy.app.handlers.load_pre:bpy.app.handlers.load_pre.append(workflow.reset)
        upgrade=studio.sunlink.upgrade_shader_links
        if upgrade not in bpy.app.handlers.load_post:bpy.app.handlers.load_post.append(upgrade)
    except Exception:
        aiui.unregister()
        if hasattr(bpy.types.Scene, "dawn_ink"):
            del bpy.types.Scene.dawn_ink
        if hasattr(bpy.types.Object,'dawn_ink_act'):del bpy.types.Object.dawn_ink_act
        for cls in reversed(done):
            bpy.utils.unregister_class(cls)
        raise

def unregister():
    atelier.clipboard.clear()
    workflow.reset()
    if workflow.reset in bpy.app.handlers.load_pre:bpy.app.handlers.load_pre.remove(workflow.reset)
    upgrade=studio.sunlink.upgrade_shader_links
    if upgrade in bpy.app.handlers.load_post:bpy.app.handlers.load_post.remove(upgrade)
    review._views.clear()
    aiui.unregister()
    miniui.mv.clear()
    cast.release()
    del bpy.types.Object.dawn_ink_act
    del bpy.types.Scene.dawn_ink
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
