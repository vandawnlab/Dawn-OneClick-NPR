# SPDX-License-Identifier: GPL-3.0-or-later
"""The same direct conversion path is used by the N panel and the Python operator."""
import json,math,time,uuid
from pathlib import Path
import bpy
import numpy as np
from bpy_extras.io_utils import ImportHelper,ExportHelper
from mathutils import Vector,Quaternion
from . import miniview as mv,minisource as ms,miniature as mm,voxelstage as vs,miniform as mf,minifile,pixelart as pa

def source(ob):
    if not ob or mv.root_of(ob):return None
    if ob.type=='MESH':return ob
    if ob.type not in {'ARMATURE','EMPTY'}:return None
    candidates=[o for o in ob.children_recursive if o.type=='MESH' and not mv.root_of(o) and not o.hide_viewport]
    return max(candidates,key=lambda o:len(o.data.vertices),default=None)

def focus(C,root,span,center,mode):
    for o in C.selected_objects:o.select_set(False)
    root.select_set(True)
    C.view_layer.objects.active=root
    C.scene.dawn_ink.page='MINI'
    C.view_layer.update()
    if C.area and C.area.type=='VIEW_3D' and not bpy.app.background:
        rv=C.area.spaces.active.region_3d
        if rv and not rv.lock_rotation:
            rv.view_perspective='ORTHO'
            rv.view_location=center
            rv.view_rotation=Quaternion((1.,0.,0.),math.pi/2)
            rv.view_distance=max(.01,span*1.52)
        if mv.windows.get(C.area.as_pointer())!=mode:mv.show(C.area,mode)

def from_mesh(C,ob,cuts,destination=None):
    from .workflow import drain
    return drain(from_steps(C,ob,cuts,destination))

def from_steps(C,ob,cuts,destination=None):
    t0=time.perf_counter()
    from . import assembly,assembled,shapegrid,puppet
    parts=assembly.group(C)
    ob=parts[0]
    src=assembled.data(C,parts)
    human=src['human']
    if human:ms.paint_points(src)
    else:shapegrid.sampling(src)
    metrics=dict(vertices=len(src['v']),triangles=int(src['raw_count']),textures=int(src['texcount']),
                 missing=int(src['unreadable']),head_bone=bool(src['rig']),samples=len(src['samples'][0] if human else src['surface']),
                 mesh_count=len(src['parts']),form='HUMAN' if human else 'SHAPE',rest=src['rest'])
    # Finish the CPU pass and validate every payload before allocating IDs.
    packs=[]
    for i,cut in enumerate(cuts):
        yield .22+.40*i/len(cuts),'采样 · '+mf.STYLES[cut]
        packs.append((mm.build if human else shapegrid.build)(src,cut))
    rig,bones=puppet.candidate(parts)
    attach=bool(human and C.scene.dawn_ink.follow_dance and rig and not puppet.identify_gaps(bones))
    if attach:packs=[puppet.articulate(pkg) for pkg in packs]
    metrics['bound']=0
    metrics['gaps']=puppet.identify_gaps(bones)if human else []
    for pkg in packs:minifile.decode(minifile.encode(pkg))
    metrics['sample_and_build_s']=round(time.perf_counter()-t0,4)
    token=uuid.uuid4().hex
    lo,hi=assembly.bounds(parts)
    length=(hi.z-lo.z)if human else max(hi-lo)
    if not math.isfinite(length) or length<1e-6:raise ValueError('物体高度无效')
    base=Vector((hi.x+.61*length,(lo.y+hi.y)/2,lo.z))
    roots=[]
    try:
        for i,pkg in enumerate(packs):
            yield .62+.36*i/len(packs),('绑定 · 'if attach else '组装 · ')+mf.STYLES[cuts[i]]
            name=(mf.STYLES[cuts[i]] if human else '原形 · '+str(pkg[0]['grid'])+' px')+' · '+ob.name[:14]
            pos=base+Vector((i*1.07*length,0.,0.))
            if destination:pos=Vector(((i-(len(packs)-1)/2)*1.07*length,0.,0.))
            root,items=mv.spawn(destination or C.scene,pkg,name,pos,length)
            roots.append(root)
            root['_di_grid_batch']=token
            root['_di_source_name']=ob.name
            root['_di_grid_method']='AUTO_SURFACE_V1' if human else 'SURFACE_GRID_V1'
            root['_di_mesh_count']=len(src['parts'])
            if attach and puppet.attach(C,destination or C.scene,root,items,pkg[0],rig,bones,parts):
                metrics['bound']+=1
        metrics['total_s']=round(time.perf_counter()-t0,4)
        for r in roots:r['_di_auto_metrics']=json.dumps(metrics,sort_keys=True)
        center=base+Vector(((len(roots)-1)*.535*length,0,.5*length))
        if not destination:focus(C,roots[len(roots)//2],length*len(roots),center,'TRIO' if len(roots)>1 else True)
    except Exception:
        for r in roots:
            group=r.users_collection[0]
            for o in list(group.objects):bpy.data.objects.remove(o,do_unlink=True)
            bpy.data.collections.remove(group)
        raise
    return roots,metrics

class DAWNINK_OT_mini(bpy.types.Operator):
    bl_idname='dawn_ink.mini'
    bl_label='一次生成三款'
    bl_description='自动整合可见部件，原件保持分离。动物、道具与机甲按原形生成'
    bl_options={'REGISTER','UNDO'}
    action:bpy.props.EnumProperty(items=[('TRIO','一次生成三款','校园、团子、精绘')]+[(k,mf.STYLES[k],'单款生成')for k in mm.SCALE],default='TRIO')
    @classmethod
    def poll(cls,C):return C.mode=='OBJECT' and C.active_object is not None and C.active_object.type in {'MESH','ARMATURE','EMPTY'} and not mv.root_of(C.active_object)
    def execute(self,C):
        try:
            cuts=list(mm.SCALE) if self.action=='TRIO' else [self.action]
            from . import checkup
            check,_=checkup.inspect(C,required=False)
            check.check()
            roots,info=from_mesh(C,source(C.active_object),cuts)
        except Exception as exc:
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        msg=('人形' if info['form']=='HUMAN' else '原形')+' · %d 个网格 · %d 款 · %d 张贴图 · %.2f 秒'%(info['mesh_count'],len(roots),info['textures'],info['total_s'])
        if info['missing']:msg+=' · %d 张不可读，已用材质底色'%info['missing']
        if info.get('bound'):msg+=' · 已绑定 %d 款'%info['bound']
        self.report({'WARNING'} if info['missing'] or check.note() else {'INFO'},msg+check.note())
        return {'FINISHED'}

class DAWNINK_OT_miniview(bpy.types.Operator):
    bl_idname='dawn_ink.mini_view'
    bl_label='立体像素预览'
    bl_description='预览会读取三维视角与分件姿态。再次按同一按钮可关闭'
    action:bpy.props.EnumProperty(items=[(v,k,'')for v,k in [('TRIO','三款同转'),('FULL','单款'),('CORNER','角落'),('OFF','关闭'),('FRONT','正面'),('LEFT','45°'),('RIGHT','315°')]])
    @classmethod
    def poll(cls,C):return bool(C.area and C.area.type=='VIEW_3D')
    def execute(self,C):
        try:
            action=self.action
            if action=='OFF':
                if mv.is_on(C.area):mv.show(C.area,mv.windows[C.area.as_pointer()])
            elif action in {'TRIO','FULL','CORNER'}:
                mv.show(C.area,{'TRIO':'TRIO','FULL':True,'CORNER':False}[action])
            else:
                ob=mv.root_of(C.active_object)
                rv=C.area.spaces.active.region_3d
                if not ob or not rv or rv.lock_rotation:raise ValueError('请选择已生成的小人，并解锁视图')
                rad=math.radians({'FRONT':0,'LEFT':-45,'RIGHT':45}[action])
                rv.view_perspective='ORTHO'
                rv.view_rotation=ob.matrix_world.to_quaternion()@Quaternion((0,0,1),rad)@Quaternion((1,0,0),math.pi/2)
                C.area.tag_redraw()
        except Exception as exc:
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}

class DAWNINK_OT_ministep(bpy.types.Operator):
    bl_idname='dawn_ink.mini_step'
    bl_label='小人动作'
    bl_options={'REGISTER','UNDO'}
    action:bpy.props.EnumProperty(items=[('WALK','两步循环','60 帧'),('STOP','移除循环','仅移除本功能添加的动作')])
    @classmethod
    def poll(cls,C):return bool(mv.root_of(C.active_object)) and C.mode=='OBJECT'
    def execute(self,C):
        root=mv.root_of(C.active_object)
        try:
            if root.get('_di_grid_method')=='SURFACE_GRID_V1':raise ValueError('原形保留整体轮廓，不套用人形步态')
            if self.action=='WALK':vs.bind(root,'WALK',C.scene.frame_current,60)
            else:vs.release(root)
            C.view_layer.update()
            mv.redraw()
        except Exception as exc:
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}

class DAWNINK_OT_miniopen(bpy.types.Operator,ImportHelper):
    bl_idname='dawn_ink.mini_open'
    bl_label='载入立体小人'
    bl_options={'REGISTER','UNDO'}
    filename_ext='.ink'
    filter_glob:bpy.props.StringProperty(default='*.ink',options={'HIDDEN'})
    @classmethod
    def poll(cls,C):return C.mode=='OBJECT'
    def execute(self,C):
        try:
            f=Path(bpy.path.abspath(self.filepath))
            if f.stat().st_size>minifile.CAP*2:raise ValueError('小人文件过大')
            pkg=minifile.decode(f.read_text('ascii').strip())
            root,_=mv.spawn(C.scene,pkg,f.stem[:24],C.scene.cursor.location)
            focus(C,root,1.55,root.location+Vector((0.,0.,.75)),True)
        except Exception as exc:
            self.report({'WARNING'},'载入失败 · '+str(exc));return {'CANCELLED'}
        return {'FINISHED'}

class DAWNINK_OT_minisave(bpy.types.Operator,ExportHelper):
    bl_idname='dawn_ink.mini_save'
    bl_label='另存立体小人'
    bl_description='导出基础像素分件与表情，不含姿态和手动网格修改'
    filename_ext='.ink'
    filter_glob:bpy.props.StringProperty(default='*.ink',options={'HIDDEN'})
    @classmethod
    def poll(cls,C):return bool(mv.root_of(C.active_object))
    def execute(self,C):
        try:
            f=Path(bpy.path.abspath(self.filepath))
            with f.open('xb') as fp:fp.write(mv.root_of(C.active_object)[mv.PAYLOAD].encode('ascii'))
        except FileExistsError:self.report({'WARNING'},'已有同名文件，请另取文件名');return {'CANCELLED'}
        except Exception as exc:self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}

class DAWNINK_OT_minisheet(bpy.types.Operator,ExportHelper):
    bl_idname='dawn_ink.mini_sheet'
    bl_label='导出八方向透明 PNG'
    bl_description='按当前姿态从 0° 起每 45° 一格。两行四列，保留原生分辨率'
    filename_ext='.png'
    filter_glob:bpy.props.StringProperty(default='*.png',options={'HIDDEN'})
    @classmethod
    def poll(cls,C):return bool(mv.root_of(C.active_object))
    def execute(self,C):
        try:
            root=mv.root_of(C.active_object)
            strip=[mv.themed(root,j*45.) for j in range(8)]
            data=pa.write_png(np.vstack([np.hstack(strip[4:]),np.hstack(strip[:4])]))
            f=Path(bpy.path.abspath(self.filepath))
            with f.open('xb') as fp:fp.write(data)
        except FileExistsError:self.report({'WARNING'},'已有同名文件，请另取文件名');return {'CANCELLED'}
        except Exception as exc:self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}

classes=(DAWNINK_OT_mini,DAWNINK_OT_miniview,DAWNINK_OT_ministep,DAWNINK_OT_miniopen,DAWNINK_OT_minisave,DAWNINK_OT_minisheet)

def draw(layout,C,ob,s):
    root=mv.root_of(ob)
    mvon=mv.is_on(C.area)
    if mvon:layout.operator('dawn_ink.mini_view',text='退出像素预览',icon='X').action='OFF'
    if not root:
        layout.prop_enum(s,'page','INKAI',text='用 AI 画多视图再立体化',icon='IMAGE_DATA')
        box=layout.box()
        box.label(text='选网格、骨架或部件父级',icon='OUTLINER_OB_ARMATURE')
        box.prop(s,'auto_parts')
        box.prop(s,'smart_slots')
        box.row().prop(s,'figure_mode',expand=True)
        box.prop(s,'follow_dance')
        box.label(text='MMD 使用静置姿势，其他网格按当前帧取样')
        row=box.row()
        row.scale_y=1.4
        row.operator('dawn_ink.mini',icon='MOD_REMESH').action='TRIO'
        row=box.row(align=True)
        for k,v in mm.SCALE.items():row.operator('dawn_ink.mini',text=mf.STYLES[k][:2]+' '+str(v[0])).action=k
        box.label(text='保留源模型 · 输出在右侧新集合')
        box.label(text='没有共同父级时，请同时选中所有部件')
    else:
        box=layout.box()
        shape=root.get('_di_grid_method')=='SURFACE_GRID_V1'
        title='原形像素' if shape else mf.STYLES.get(root.get('_di_cut'),'立体像素')
        box.label(text=title+'   /   %s px'%root.get('_di_grid_size','?'),icon='MOD_REMESH')
        if root.get('_di_grid_method')=='AI_TURNAROUND_V1':
            box.label(text='多视图重建 · 六向贴色')
            if root.get('_di_tail_cells'):box.label(text='长尾方向已匹配原网格',icon='CHECKMARK')
        if root.get('_di_grid_method') in {'AUTO_SURFACE_V1','SURFACE_GRID_V1'}:
            box.label(text=str(root.get('_di_mesh_count',1))+' 网格 · '+str(root.get('_di_source_name','')))
        row=box.row(align=True)
        current=mv.windows.get(C.area.as_pointer())
        if root.get('_di_grid_batch'):
            row.operator('dawn_ink.mini_view',text='三款同转',depress=current=='TRIO').action='TRIO'
        row.operator('dawn_ink.mini_view',text='单款',depress=current is True).action='FULL'
        row.operator('dawn_ink.mini_view',text='角落',depress=current is False).action='CORNER'
        row=box.row(align=True)
        for a,t in [('LEFT','45°'),('FRONT','正面'),('RIGHT','315°')]:
            row.operator('dawn_ink.mini_view',text=t).action=a
        box.label(text='中键拖动 · 在视图里同步旋转')
        box.label(text='预览使用生成时的分件与色板')
        head=vs.parts(root).get('head')
        if root.get('_di_bound'):
            rig=root.get('_di_source_rig')
            box.label(text='动作跟随 · '+(rig.name if rig else '骨架已移除'),icon='ARMATURE_DATA')
            box.label(text='空格播放 · 在原骨架或形态键上改动作')
        if head and 'di_expression' in head:
            if head.get('_di_mood_source'):box.label(text='表情跟随 · 五档像素口型',icon='SHAPEKEY_DATA')
            else:box.prop(head,'["di_expression"]',text='表情  0–4',slider=True)
        if not shape and not root.get('_di_bound'):
            row=box.row(align=True)
            row.operator('dawn_ink.mini_step',text='两步循环',icon='PLAY').action='WALK'
            row.operator('dawn_ink.mini_step',text='撤下循环').action='STOP'
        box.operator('dawn_ink.mini_sheet',icon='IMAGE_DATA')
        box.operator('dawn_ink.mini_save',icon='EXPORT')
    layout.operator('dawn_ink.mini_open',icon='IMPORT')
    if root:layout.prop_enum(s,'page','INKAI',text='返回 AI 小人',icon='IMAGE_DATA')
