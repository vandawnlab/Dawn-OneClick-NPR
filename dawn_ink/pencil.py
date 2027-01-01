# SPDX-License-Identifier: GPL-3.0-or-later
"""Camera contours and a separate, editable, unlit 3D ink layer."""
import bpy, math
from mathutils import Vector
from . import profiles,convert
MARK='_di_grease_07'
TARGET='_di_sheet_target'
AUTO='AUTO'
HAND='HAND'
SCOPE='_di_sheet_scope'
LAYER='景物 · 相机轮廓'
DRAW='手绘 · 贴面'
PAL={'LEAF':'435338','PLUM':'4d3855','SIENNA':'70452f','BLUE':'2d4765','CREAM':'fff1bd'}
def linear(raw):
    a=[int(raw[i:i+2],16)/255 for i in (0,2,4)]
    return tuple(v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in a)

def color(s):
    return tuple(s.pen_draw_color) if s.pen_tone=='OWN' else linear(PAL[s.pen_tone])

def marked(ob,which=None):
    return ob is not None and ob.type=='GREASEPENCIL' and ob.get(MARK) in ((which,) if which else (AUTO,HAND))

def focus(context,ob):
    context.view_layer.update()
    if not ob or ob.name not in context.view_layer.objects or not ob.visible_get(view_layer=context.view_layer) or ob.hide_select:
        raise ValueError('对象未显示或不可选，请先在大纲视图中启用')
    for item in context.selected_objects:item.select_set(False)
    ob.select_set(True);context.view_layer.objects.active=ob

def protected(ob):
    if not ob or ob.type!='MESH':return False
    if ob.get('_di_grid_part'):return True
    for sl in ob.material_slots:
        m=sl.material
        if not m:continue
        if convert.managed(m):role=m.get(convert.ROLE)
        else:role=profiles.classify(ob,m,convert.inspect(m)[0])
        if role in {'FACE','EYE','SCLERA','TEETH','MOUTH','EXPRESSION'}:return True
    return False

def source(context,s,kind=AUTO,check=True):
    sc=context.scene
    obj=context.active_object
    scope='OBJECT' if kind==HAND else s.pen_scope
    if marked(obj):
        obj=obj.get(TARGET) if obj.get(SCOPE)=='OBJECT' else None
    if scope=='OBJECT':
        if not obj or obj.type!='MESH':raise ValueError('先选中要勾线或手绘的网格')
        target=obj
        pool=(obj,)
    elif scope=='COLLECTION':
        target=s.pen_source
        if not target or target==sc.collection or target not in sc.collection.children_recursive:
            raise ValueError('请选择当前场景内的集合')
        pool=target.all_objects
    else:
        target=None;pool=sc.objects
    if check and s.pen_protect:
        for item in pool:
            if protected(item):
                raise ValueError('已保护角色脸部。请选择独立的道具或环境集合')
    return scope,target

def find(sc,kind,scope,target):
    return next((o for o in sc.objects if marked(o,kind) and o.get(SCOPE)==scope and o.get(TARGET)==target),None)

def paper(context,s,kind):
    sc=context.scene
    if kind==AUTO and not sc.camera:raise ValueError('请先指定场景相机，线条画按相机视角生成')
    scope,target=source(context,s,kind)
    ob=find(sc,kind,scope,target)
    if ob is not None:
        if ob.library or not ob.is_editable or not ob.data.is_editable:raise ValueError('蜡笔为链接数据，请先转为本地副本')
        return ob,False
    tag=('DI · 轮廓 · ' if kind==AUTO else 'DI · 手绘 · ')+(target.name if target else sc.name)
    data=bpy.data.grease_pencils.new(tag)
    ob=bpy.data.objects.new(tag,data)
    mat=None
    try:
        sc.collection.objects.link(ob)
        ob[MARK]=kind;ob[SCOPE]=scope
        if target:ob[TARGET]=target
        data.stroke_depth_order='3D'
        ob.show_in_front=False
        la=data.layers.new(LAYER if kind==AUTO else DRAW,set_active=True)
        la.use_onion_skinning=False;la.use_lights=False
        mat=ink(ob,color(s),s.pen_dotted and kind==HAND)
        if kind==AUTO:
            mod=ob.modifiers.new('DI · 线条画','LINEART')
            mod.source_type=scope
            if scope=='COLLECTION':mod.source_collection=target
            if scope=='OBJECT':mod.source_object=target
            mod.target_layer=la.name;mod.target_material=mat
            mod.use_crease=mod.use_loose=mod.use_intersection=mod.use_edge_mark=False
            mod.use_material=mod.use_shadow=mod.use_light_contour=False
            mod.level_start=0;mod.level_end=0
            mod.use_multiple_levels=False
            mod.use_contour=True
        else:
            la.frames.new(min(sc.frame_start,sc.frame_current))
            ob.parent=target
            ob.matrix_parent_inverse=target.matrix_world.inverted_safe()
            ob.modifiers.new('DI · 手绘粗细','GREASE_PENCIL_THICKNESS')
        set_style(ob,s)
    except Exception:
        bpy.data.objects.remove(ob,do_unlink=True)
        if not data.users:bpy.data.grease_pencils.remove(data)
        if mat and not mat.users:bpy.data.materials.remove(mat)
        raise
    return ob,True

def ink(ob,rgb,dots=False):
    mat=bpy.data.materials.new('DI · 点墨' if dots else 'DI · 笔墨')
    bpy.data.materials.create_gpencil_data(mat)
    ob.data.materials.append(mat)
    mat.grease_pencil.color=(*rgb,1.)
    mat.grease_pencil.fill_color=(0.,0.,0.,0.)
    mat.grease_pencil.mode='DOTS' if dots else 'LINE'
    ob.active_material_index=len(ob.data.materials)-1
    return mat

def modifier(ob):
    kind='LINEART' if marked(ob,AUTO) else 'GREASE_PENCIL_THICKNESS'
    return next((m for m in ob.modifiers if m.type==kind),None)

def set_style(ob,s):
    mod=modifier(ob)
    if not mod:raise ValueError('找不到对应的蜡笔修改器')
    auto=marked(ob,AUTO)
    mat=mod.target_material if auto else ob.active_material
    if not mat or not mat.is_grease_pencil or not mat.is_editable:raise ValueError('请选择可编辑的蜡笔材质')
    if auto and mod.is_baked:raise ValueError('轮廓已烘焙，请在原生修改器中编辑')
    if auto and ob.data.layers.get(mod.target_layer) is None:raise ValueError('请先在修改器中指定轮廓图层')
    mat.grease_pencil.color=(*color(s),s.pen_alpha)
    mat.grease_pencil.mode='DOTS' if s.pen_dotted and not auto else 'LINE'
    if auto:
        mod.use_crease=s.pen_angles
        mod.use_material=s.pen_seams
        mod.use_intersection=s.pen_cross
        mod.radius=s.pen_radius
        mod.opacity=1.
        mod.stroke_depth_offset=s.pen_offset
    else:mod.thickness_factor=s.pen_factor
    ob.data.update_tag()
    ob.update_tag()

def draw_layer(ob,frame):
    la=ob.data.layers.active
    if not la or la.lock or la.hide:raise ValueError('请先选中可见、未锁定的笔画图层')
    prev=max((f for f in la.frames if f.frame_number<=frame),key=lambda f:f.frame_number,default=None)
    f=prev or la.frames.new(frame)
    return f.drawing

def path(ob,points,radius,index=None,frame=1,opacity=1.,taper=.88):
    """Commit a world-space path as an editable Grease Pencil stroke."""
    if not points:return
    d=draw_layer(ob,frame)
    n=len(points);W=ob.matrix_world.inverted_safe()
    rsc=1./max(1.e-6,sum(abs(u)for u in ob.matrix_world.to_scale())/3.)
    d.add_strokes([n])
    st=d.strokes[-1];st.material_index=ob.active_material_index if index is None else index
    st.fill_opacity=0.
    for j,p in enumerate(st.points):
        p.position=W@Vector(points[j])
        t=1. if n<3 else (1.-taper)+taper*math.sin(math.pi*(j+.22)/(n-.56))**.62
        p.radius=rsc*radius*t;p.opacity=opacity
    d.tag_positions_changed()
    ob.data.update_tag()

def place(context,ob):
    ts=context.scene.tool_settings
    sc=context.scene
    if sc.get('_di_place_07'):raise ValueError('请先结束上一次贴面绘制')
    prev=(ts.gpencil_stroke_placement_view3d,ts.gpencil_surface_offset)
    old=context.active_object
    focus(context,ob)
    try:
        ts.gpencil_stroke_placement_view3d='SURFACE'
        ts.gpencil_surface_offset=sc.dawn_ink.pen_lift
        if bpy.ops.object.mode_set(mode='PAINT_GREASE_PENCIL')!={'FINISHED'}:raise RuntimeError('无法进入蜡笔绘制')
        sc['_di_place_07']={'placement':prev[0],'offset':prev[1],'writer':ob,'lift':ts.gpencil_surface_offset}
    except Exception:
        ts.gpencil_stroke_placement_view3d,ts.gpencil_surface_offset=prev
        if context.mode=='OBJECT' and old:focus(context,old)
        raise

def end(context):
    sc=context.scene;ts=sc.tool_settings
    saved=sc.get('_di_place_07')
    if not saved:raise ValueError('当前没有贴面绘制')
    ob=saved.get('writer')
    if context.mode!='OBJECT':
        if context.active_object!=ob:raise ValueError('请在物体模式下还原工具设置')
        bpy.ops.object.mode_set(mode='OBJECT')
    if ts.gpencil_stroke_placement_view3d=='SURFACE':
        ts.gpencil_stroke_placement_view3d=saved['placement']
    if abs(ts.gpencil_surface_offset-saved['lift'])<1.e-6:ts.gpencil_surface_offset=saved['offset']
    del sc['_di_place_07']
    if ob and ob.get(TARGET) and ob[TARGET].name in context.view_layer.objects:
        try:focus(context,ob[TARGET])
        except ValueError:pass
