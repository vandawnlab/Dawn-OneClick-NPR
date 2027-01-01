# SPDX-License-Identifier: GPL-3.0-or-later
"""One selection yields five comparable mesh scenes and one local three-grid scene.
No model files are written, sent over the network or replaced by this operator.
"""
import bpy,math,time,uuid
from mathutils import Vector,Quaternion
from . import assembly,convert,miniui,miniview,timelink

VIEWS={'ORIGINAL':'原材质','ORBIT':'星轨','COMIC':'美漫','PIXEL':'像素','HYBRID':'半写实','GRIDS':'三款立体像素'}
KEY='_di_board_token'
# A comparison is a view into copies. Only retain Python scalars, never RNA
# references across undo or file changes.
_views={}
def viewport(a):
    sp=a.spaces.active
    rv=sp.region_3d;sh=sp.shading
    return dict(overlays=sp.overlay.show_overlays,gizmo=sp.show_gizmo,clip=(sp.clip_start,sp.clip_end),
        perspective=rv.view_perspective,rotation=tuple(rv.view_rotation),center=tuple(rv.view_location),
        distance=rv.view_distance,shading=sh.type,lights=sh.use_scene_lights_render,
        world=sh.use_scene_world_render,compositor=sh.use_compositor)

def reset_view(a,state):
    sp=a.spaces.active;rv=sp.region_3d;sh=sp.shading
    sp.overlay.show_overlays=state['overlays'];sp.show_gizmo=state['gizmo']
    sp.clip_start,sp.clip_end=state['clip']
    if rv and not rv.lock_rotation:
        rv.view_perspective=state['perspective'];rv.view_rotation=Quaternion(state['rotation'])
        rv.view_location=Vector(state['center']);rv.view_distance=state['distance']
    sh.type=state['shading'];sh.use_compositor=state['compositor']
    sh.use_scene_world_render=state['world'];sh.use_scene_lights_render=state['lights']

def remember(a,key):
    if len(_views)>=16:_views.pop(next(iter(_views)))
    _views[(a.as_pointer(),key)]=viewport(a)

def show(C,dest,mode,key):
    timelink.advance(C.scene,dest)
    a=C.area
    if not a or a.type!='VIEW_3D':
        C.window.scene=dest
        return
    sp=a.spaces.active
    rv=sp.region_3d
    identity=(a.as_pointer(),key)
    within=C.scene.get(KEY)==key
    if not within:remember(a,key)
    if miniview.is_on(a):miniview.show(a,miniview.windows[a.as_pointer()])
    q=rv.view_rotation.copy() if within else Quaternion((1.,0.,0.),math.pi/2.)
    C.window.scene=dest
    if mode=='SOURCE':
        old=_views.pop(identity,None)
        if old:reset_view(a,old)
        a.tag_redraw()
        return
    sp.overlay.show_overlays=False;sp.show_gizmo=False
    if rv and not rv.lock_rotation:
        rv.view_perspective='ORTHO';rv.view_rotation=q
    if mode=='GRIDS':
        sp.shading.type='SOLID'
        root=miniview.root_of(C.active_object)
        if not root:
            root=next((x for x in dest.objects if x.get('_di_grid_batch') and miniview.root_of(x)),None)
            if root:C.view_layer.objects.active=root
        if root:miniview.show(a,'TRIO')
    else:
        v=dest['_di_subject_view']
        if rv and not rv.lock_rotation:
            rv.view_location=Vector(v[:3])
            reg=next((r for r in a.regions if r.type=='WINDOW'),None)
            ratio=1.75
            if reg:
                left,right=miniview.free_width(a,reg)
                span=min(reg.width-2*left,2*right-reg.width)
                ratio=max(reg.width,reg.height)/max(1,min(max(span,reg.width*.34),reg.height))
            rv.view_distance=float(v[3])*max(1.,ratio)*sp.lens/65.
            sp.clip_start=max(.00001,v[3]*.00015);sp.clip_end=max(100.,v[3]*20.)
        sp.shading.type='RENDERED'
        sp.shading.use_scene_lights_render=True;sp.shading.use_scene_world_render=True
        sp.shading.use_compositor='ALWAYS'
    a.tag_redraw()

def make(label,token,origin,mode,src,kind):
    sc=bpy.data.scenes.new('Dawn · '+VIEWS[mode]+' · '+label[:19])
    sc[KEY]=token
    sc['_di_mode']=mode
    sc['_di_review_source']=origin
    sc['_di_review_count']=len(src)
    sc['_di_stamp']=time.time()
    sc['_di_form']=kind
    timelink.timing(origin,sc,markers=True)
    sc.frame_set(origin.frame_current,subframe=origin.frame_subframe)
    sc.render.engine='BLENDER_EEVEE'
    sc.render.resolution_percentage=100
    sc.render.resolution_x=1080;sc.render.resolution_y=1080
    sc.eevee.taa_samples=8
    sc.eevee.use_taa_reprojection=False
    sc.view_settings.view_transform='Standard'
    sc.view_settings.look='None'
    sc.world=bpy.data.worlds.new('Dawn · 预览光')
    bg=next((x for x in sc.world.node_tree.nodes if x.type=='BACKGROUND'),None)
    if bg:
        bg.inputs[0].default_value=(.255,.347,.474,1.)
        bg.inputs[1].default_value=.95
    sc.dawn_ink.auto_parts=origin.dawn_ink.auto_parts
    sc.dawn_ink.smart_slots=origin.dawn_ink.smart_slots
    sc.dawn_ink.motion_shadows=origin.dawn_ink.motion_shadows
    sc.dawn_ink.follow_dance=origin.dawn_ink.follow_dance
    return sc

def camera(sc,lo,hi,parts):
    lo,hi=timelink.camera_box(parts,lo,hi)
    # Horizontal radius of the evaluated surface (a box overestimates diagonal props).
    import numpy as np
    mid=(lo+hi)/2.
    mid.z=(hi.z+lo.z)*.5
    radius=0.
    dg=bpy.context.evaluated_depsgraph_get()
    for item in parts:
        ob=item.evaluated_get(dg)
        v=ob.data.vertices
        if not v:continue
        vec=np.empty(len(v)*3,dtype=np.float32)
        v.foreach_get('co',vec)
        mat=np.asarray(ob.matrix_world)
        q=vec.reshape(-1,3)@mat[:2,:3].T+(mat[:2,3]-np.array(mid[:2]))
        radius=max(radius,float(np.sqrt(np.max(np.einsum('ij,ij->i',q,q)))))
    h=max(.00001,hi.z-lo.z)
    span=max(radius*2,h)*1.123
    cam=bpy.data.cameras.new('Dawn · 正交')
    ob=bpy.data.objects.new(cam.name,cam)
    sc.collection.objects.link(ob)
    cam.type='ORTHO'
    cam.ortho_scale=span
    cam.clip_start=max(span*.0001,.00001)
    cam.clip_end=max(100.,span*10)
    ob.location=mid+Vector((0.,-span*3,0.))
    ob.rotation_euler=(math.pi/2,0.,0.)
    sc.camera=ob
    sc['_di_subject_view']=[float(x)for x in (*mid,span)]
    return span

def duplicate(sc,parts):
    # Mesh copies retain UV layers, drivers, shape keys, vertex groups and bind transforms.
    # Rig and parent IDs are read-only dependencies shared across scenes.
    deps=set()
    for part in parts:
        deps.update(x for x in assembly.ancestors(part) if x.type in {'ARMATURE','EMPTY'})
        rig=assembly.armature(part)
        if rig:deps.add(rig)
    for dep in deps:
        if dep.name not in sc.objects:sc.collection.objects.link(dep)
    mapping={}
    for ob in parts:
        copy=ob.copy()
        copy.hide_select=False
        copy.data=ob.data.copy()
        sc.collection.objects.link(copy)
        mapping[ob]=copy
    for old,new in mapping.items():
        if old.parent in mapping:new.parent=mapping[old.parent]
        timelink.live(old,new)
        for mod in new.modifiers:
            for key in ('object','target','mirror_object','offset_object','origin'):
                if hasattr(mod,key) and getattr(mod,key) in mapping and not mod.is_property_readonly(key):
                    setattr(mod,key,mapping[getattr(mod,key)])
    return list(mapping.values())

class Report:
    def __init__(self):self.message=''
    def report(self,flags,message):self.message=message

def stages(C,original,parts,token,label):
    from . import looks,speed
    scenes={}
    pix=make(label,token,original,'GRIDS',parts,'')
    scenes['GRIDS']=pix
    it=miniui.from_steps(C,parts[0],['CAMPUS','PUFF','DETAIL'],destination=pix)
    while True:
        try:level,task=next(it)
        except StopIteration as result:
            roots,metrics=result.value
            break
        yield .03+.155*level,task
    pix['_di_form']=metrics['form']
    pix.view_layers[0].update()
    pix.view_layers[0].objects.active=roots[1]
    roots[1].select_set(True,view_layer=pix.view_layers[0])
    pix.dawn_ink.page='MINI'
    source_rig=assembly.armature(parts[0])
    animated=source_rig and source_rig.animation_data
    for j,mode in enumerate(VIEWS):
        if mode=='GRIDS':continue
        base=.19 if not j else .23+.19*(j-1)
        yield base,'建立'+VIEWS[mode]+'场景'
        sc=make(label,token,original,mode,parts,metrics['form'])
        scenes[mode]=sc
        items=duplicate(sc,parts)
        C.window.scene=sc
        C.view_layer.update()
        C.view_layer.objects.active=items[0]
        for o in items:o.select_set(True)
        sc.frame_set(original.frame_current,subframe=original.frame_subframe)
        C.view_layer.update()
        lo,hi=assembly.bounds(items)
        camera(sc,lo,hi,items)
        if bpy.ops.dawn_ink.studio('EXEC_DEFAULT',False)!={'FINISHED'}:raise ValueError('无法创建对照灯光')
        if mode!='ORIGINAL':
            if bpy.ops.dawn_ink.look('EXEC_DEFAULT',False,style=mode)!={'FINISHED'}:raise ValueError('未能载入画风')
            status=Report()
            it=looks.finish_steps(status,C)
            try:
                while True:
                    try:level,task=next(it)
                    except StopIteration as result:
                        if result.value!={'FINISHED'} or not sc.compositing_node_group:
                            raise ValueError(status.message or '未完成画风 '+VIEWS[mode])
                        break
                    yield base+.19*level,VIEWS[mode]+' · '+task
            finally:it.close()
            sc['_di_review_slots']=sum(convert.managed(slot.material) for ob in items for slot in ob.material_slots)
            if animated and (animated.action or animated.nla_tracks):
                for o in items:
                    if speed.targets(o):speed.set_fast(o,True)
        C.view_layer.update()
    return scenes,metrics

def make_steps(C):
    from . import workflow,checkup
    original=C.scene
    if not C.window:raise ValueError('请在 Blender 窗口中创建对照场景')
    a0=C.view_layer
    origin_active=C.active_object
    original_chosen=C.selected_objects[:]
    report,parts=checkup.inspect(C)
    report.check()
    token=uuid.uuid4().hex
    it=stages(C,original,parts,token,origin_active.name)
    complete=False
    ledger=workflow.Transaction()
    try:
        yield .025,'体检完成 · 三款立体像素'
        during=original
        while True:
            if C.window.scene!=original or C.active_object!=origin_active or set(C.selected_objects)!=set(original_chosen):
                raise ValueError('生成期间选择已变化')
            try:
                if during!=original:C.window.scene=during
                task=ledger.step(it)
            except StopIteration as done:
                scenes,metrics=done.value
                complete=True
                metrics['notice']=report.note()
                return scenes,metrics
            finally:
                during=C.window.scene
                if during!=original:C.window.scene=original
                C.window.view_layer=a0
                if C.view_layer.objects.active!=origin_active:C.view_layer.objects.active=origin_active
                for ob in original_chosen:
                    if not ob.select_get():ob.select_set(True)
            yield task
    finally:
        it.close()
        if not complete:ledger.rollback()

def make_set(C):
    from .workflow import drain
    return drain(make_steps(C))

def generate(C):
    scenes,m=yield from make_steps(C)
    return '完成七种对照 · %d 个网格 · 绑定 %d 款%s'%(m['mesh_count'],m['bound'],m['notice'])

def available(sc):
    if sc.get(KEY):return sc.get(KEY)
    latest=max((s for s in bpy.data.scenes if s.get(KEY) and s.get('_di_review_source')==sc),
        key=lambda s:s.get('_di_stamp',0.),default=None)
    return latest.get(KEY) if latest else None

class DAWNINK_OT_review(bpy.types.Operator):
    bl_idname='dawn_ink.review'
    bl_label='一次生成七种对照'
    bl_description='先体检，再建立原材质、四种画风和三款本地立体像素。保留原场景，不联网。Esc 可在步骤之间取消'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,C):return C.mode=='OBJECT' and C.active_object is not None and C.active_object.type in {'MESH','EMPTY','ARMATURE'} and not C.scene.get(KEY) and not miniview.root_of(C.active_object)
    def invoke(self,C,event):
        from . import workflow
        if bpy.app.background:return self.execute(C)
        return workflow.begin(self,C,generate(C),'七种对照')
    def modal(self,C,event):
        from . import workflow
        return workflow.modal(self,C,event)
    def cancel(self,C):
        from . import workflow
        if workflow.active:workflow.active.close(C)
    def execute(self,C):
        from . import workflow
        if workflow.active:return {'CANCELLED'}
        try:message=workflow.drain(generate(C))
        except Exception as exc:
            import traceback
            traceback.print_exc()
            self.report({'WARNING'},'未完成对照 · '+str(exc))
            return {'CANCELLED'}
        self.report({'INFO'},message)
        return {'FINISHED'}

class DAWNINK_OT_review_switch(bpy.types.Operator):
    bl_idname='dawn_ink.review_switch'
    bl_label='查看对照场景'
    bl_description='切换同一批结果。按住中键可自由转动'
    mode:bpy.props.StringProperty(options={'SKIP_SAVE'})
    @classmethod
    def poll(cls,C):return bool(C.window and C.mode=='OBJECT')
    def execute(self,C):
        key=available(C.scene)
        dest=(C.scene.get('_di_review_source')if self.mode=='SOURCE' else
              next((s for s in bpy.data.scenes if s.get(KEY)==key and s.get('_di_mode')==self.mode),None))
        if not dest or not key:return {'CANCELLED'}
        show(C,dest,self.mode,key)
        return {'FINISHED'}

def draw(C,layout):
    sc=C.scene
    if not sc.get(KEY) and not miniview.root_of(C.active_object):
        from . import checkup
        row=layout.row(align=True)
        row.operator('dawn_ink.review',icon='SCENE_DATA',text='生成七种对照')
        row.operator('dawn_ink.health',icon='VIEWZOOM',text='模型体检')
        row=layout.row(align=True)
        row.prop(sc.dawn_ink,'motion_shadows',text='稳定阴影')
        row.prop(sc.dawn_ink,'follow_dance',text='像素绑定')
        checkup.draw(C,layout)
    if not available(sc):return
    box=layout.box()
    for group in (('ORIGINAL','ORBIT','COMIC'),('PIXEL','HYBRID','GRIDS')):
        row=box.row(align=True)
        for k in group:
            row.operator('dawn_ink.review_switch',text=VIEWS[k],depress=sc.get('_di_mode')==k).mode=k
    if sc.get(KEY):box.operator('dawn_ink.review_switch',text='回到原场景',icon='BACK').mode='SOURCE'
classes=(DAWNINK_OT_review,DAWNINK_OT_review_switch)
