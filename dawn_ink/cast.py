# SPDX-License-Identifier: GPL-3.0-or-later
"""Selected cast controls and an isolated background folder processor."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import time
import bpy
from . import tune,bank,convert

ACTIVE={}
STATUS=''

def tint_nodes(ob):
    seen=set()
    for slot in ob.material_slots:
        mat=slot.material
        if not convert.managed(mat) or mat in seen or mat.get(convert.ROLE)!='FACE' or not mat.node_tree:continue
        seen.add(mat)
        n=mat.node_tree.nodes.get('Dawn Ink')
        if n and n.inputs.get('暗部乘色') and not n.inputs['暗部乘色'].is_linked:yield n.inputs['暗部乘色']

def sync(context,which):
    src=context.active_object
    if not src or not src.select_get() or not convert.eligible(src):raise ValueError('请把调好的角色设为活动物体')
    values={}
    for role,_,node,keys in tune.nodes(src):
        if which not in {'ALL',role}:continue
        for socket,key in zip(node.inputs,keys):
            if not socket.is_linked:values.setdefault(key,socket.default_value)
    color=next(tint_nodes(src),None) if which in {'ALL','COLOR'} else None
    if not values and color is None:raise ValueError('活动角色没有对应的实时参数')
    changed=0
    # Never write through shared groups or materials to an unselected actor.
    others=[o for o in context.selected_objects if o!=src and convert.eligible(o)]
    targets=set(others)
    protected=set()
    for ob in bpy.data.objects:
        if ob.type!='MESH' or ob in targets:continue
        for _,_,node,_ in tune.nodes(ob):protected.add(node.id_data)
        if color:
            for socket in tint_nodes(ob):protected.add(socket.id_data)
    for item in others:
        done=False
        for _,_,node,keys in tune.nodes(item):
            if node.id_data in protected:continue
            for socket,key in zip(node.inputs,keys):
                if key in values and not socket.is_linked:
                    socket.default_value=values[key]
                    done=True
        if color:
            for socket in tint_nodes(item):
                if socket.id_data not in protected:
                    socket.default_value=color.default_value[:]
                    done=True
        changed+=int(done)
    return changed

class DAWNINK_OT_sync_cast(bpy.types.Operator):
    """将活动角色的实时参数同步到其他所选角色，不替换各自 SDF、贴图与笔触"""
    bl_idname='dawn_ink.sync_cast'
    bl_label='同步所选角色'
    bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        try:
            count=sync(context,context.scene.dawn_ink.cast_part)
            if not count:raise ValueError('请再选一个已套用画风且材质独立的角色')
            self.report({'INFO'},'已同步 %d 个角色'%count)
            return {'FINISHED'}
        except Exception as exc:
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}

def inputs(source,kind,recursive,out):
    common={'.glb','.gltf','.fbx','.obj'}
    ext={'BLEND':{'.blend'},'PMX':{'.pmx'},'BOTH':{'.pmx','.blend'},'MESHES':common,'EVERY':common|{'.blend','.pmx'}}[kind]
    result=[]
    for path in (source.rglob('*') if recursive else source.glob('*')):
        if path.suffix.casefold() not in ext or path.is_symlink() or not path.is_file():continue
        resolved=path.resolve()
        if source not in resolved.parents or (source in out.parents and out in resolved.parents):continue
        if any(part.startswith('DawnInk-Run-') for part in resolved.relative_to(source).parts[:-1]):continue
        result.append(str(resolved))
    return sorted(result,key=str.casefold)

def start(s):
    global STATUS
    if ACTIVE:raise ValueError('已有一个队列在运行')
    if not s.batch_folder.strip() or not s.batch_target.strip():raise ValueError('请选择来源与结果目录')
    source=Path(bpy.path.abspath(s.batch_folder)).resolve()
    out=Path(bpy.path.abspath(s.batch_target)).resolve()
    if not source.is_dir():raise ValueError('来源目录不存在')
    files=inputs(source,s.batch_kind,s.batch_recursive,out)
    if not files:raise ValueError('没有匹配的模型文件')
    if not bpy.app.binary_path:raise ValueError('请使用 Blender 桌面版启动后台任务')
    worker=Path(__file__).with_name('worker.py').resolve()
    out.mkdir(parents=True,exist_ok=True)
    root=Path(tempfile.mkdtemp(prefix='DawnInk-Run-'+time.strftime('%Y%m%d-%H%M%S')+'-',dir=out))
    data=dict(files=files,size=s.batch_size,save=s.batch_save,look=s.batch_look,portrait=s.batch_portrait,
              profiles=str(bank.folder(s)) if s.batch_match else '',multi=s.batch_multi)
    (root/'queue.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    cmd=[bpy.app.binary_path,'--background','--factory-startup','--disable-autoexec','--python-exit-code','1','-P',str(worker),'--',str(root)]
    kwargs={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
    with (root/'run.log').open('wb') as log:
        child=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,**kwargs)
    ACTIVE.update(root=root,process=child,count=len(files))
    s.batch_last=str(root)
    STATUS='正在启动 · %d 份模型'%len(files)
    if not bpy.app.timers.is_registered(poll):bpy.app.timers.register(poll,first_interval=1.,persistent=True)
    return root

def poll():
    global STATUS
    if not ACTIVE:return None
    root=ACTIVE['root']
    code=ACTIVE['process'].poll()
    try:
        info=json.loads((root/'status.json').read_text(encoding='utf8'))
        STATUS=info['status']
    except (OSError,KeyError,ValueError):
        if code is not None:STATUS='任务结束，请查看 run.log'
    if code is not None:
        if code:STATUS='任务异常结束 · 请查看 run.log'
        ACTIVE.clear()
    wm=bpy.context.window_manager
    if wm:
        for window in wm.windows:
            for area in window.screen.areas:
                if area.type=='VIEW_3D':area.tag_redraw()
    return 1.5 if ACTIVE else None

def release():
    if bpy.app.timers.is_registered(poll):bpy.app.timers.unregister(poll)
    if ACTIVE:
        try:(ACTIVE['root']/'cancel').touch()
        except OSError:pass
        ACTIVE.clear()

class DAWNINK_OT_batch(bpy.types.Operator):
    """在独立的 Blender 后台进程里处理文件。每次建立独立目录，不改源工程"""
    bl_idname='dawn_ink.batch'
    bl_label='模型文件夹队列'
    cancel_job:bpy.props.BoolProperty(default=False,options={'SKIP_SAVE'})
    def execute(self,context):
        try:
            if self.cancel_job:
                if not ACTIVE:raise ValueError('当前没有任务')
                (ACTIVE['root']/'cancel').touch()
                self.report({'INFO'},'当前模型结束后停止')
            else:
                root=start(context.scene.dawn_ink)
                self.report({'INFO'},'已启动后台队列 · '+root.name)
            return {'FINISHED'}
        except Exception as exc:
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}

classes=(DAWNINK_OT_sync_cast,DAWNINK_OT_batch)
