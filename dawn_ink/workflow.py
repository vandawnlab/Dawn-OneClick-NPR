# SPDX-License-Identifier: GPL-3.0-or-later
"""Cooperative generation with ID ownership tracking scoped to each work slice."""
import bpy,time,traceback
from bpy.app.handlers import persistent
_types=('scenes','collections','objects','meshes','armatures','worlds','cameras','lights',
        'materials','node_groups','images','actions','curves','textures')
active=None
def ids():
    return {k:{a.session_uid for a in getattr(bpy.data,k)} for k in _types}

def drain(iterator):
    while True:
        try:next(iterator)
        except StopIteration as done:return done.value

class Transaction:
    def __init__(self):
        self.added={k:set()for k in _types}
    def step(self,it):
        before=ids()
        try:return next(it)
        finally:
            for k,group in ids().items():self.added[k].update(group-before[k])
    def rollback(self):
        # Never purge pre-existing orphans or unrelated objects added between
        # work slices. Newly created IDs are confined to the disposable board.
        candidates=[a for k,added in self.added.items()for a in getattr(bpy.data,k)
                  if a.session_uid in added and not a.library]
        if not candidates:return
        refs=bpy.data.user_map(subset=set(candidates))
        marked=set(candidates)
        # A user can link a provisional item to another scene from another
        # window. In that case preserve it and everything it depends upon.
        while True:
            keep={a for a in marked if any(u not in marked and
                  u.bl_rna.identifier not in {'WindowManager','WorkSpace','Screen','Key'} for u in refs.get(a,()))}
            if not keep:break
            marked.difference_update(keep)
        if marked:bpy.data.batch_remove(list(marked))
        for group in self.added.values():group.clear()

def redraw(C):
    for win in C.window_manager.windows:
        for a in win.screen.areas:
            if a.type=='VIEW_3D':a.tag_redraw()

class Job:
    def __init__(self,C,iterator,label):
        self.window=C.window
        self.scene=C.scene.session_uid
        self.iterator=iterator
        self.start=time.perf_counter()
        self.title=label
        self.label='检查选择与材质'
        self.value=0.;self.until=0.;self.stop=False
        self.wm=C.window_manager
        self.timer=self.wm.event_timer_add(.08,window=C.window)
        self.wm.progress_begin(0,100)
        redraw(C)
    def close(self,C):
        global active
        if active is not self:return
        active=None
        try:
            self.iterator.close()
        finally:
            self.wm.event_timer_remove(self.timer)
            self.wm.progress_end()
            redraw(C)
    def advance(self,op,C):
        try:
            self.value,self.label=next(self.iterator)
            self.wm.progress_update(self.value*100.)
            redraw(C)
            # Let Blender paint the new progress before starting a slow stage.
            self.until=time.perf_counter()+.035
            return {'RUNNING_MODAL'}
        except StopIteration as done:
            self.close(C)
            op.report({'INFO'},done.value)
            return {'FINISHED'}
        except Exception as err:
            traceback.print_exc()
            self.close(C)
            op.report({'WARNING'},'生成中断 · '+str(err))
            return {'CANCELLED'}

def begin(op,C,iterator,label):
    global active
    if active or not C.window:return {'CANCELLED'}
    active=Job(C,iterator,label)
    C.window_manager.modal_handler_add(op)
    return {'RUNNING_MODAL'}

def modal(op,C,e):
    job=active
    if not job or job.window!=C.window:return {'CANCELLED'}
    if job.stop or C.scene.session_uid!=job.scene or C.mode!='OBJECT' or (e.type in {'ESC','RIGHTMOUSE'}and e.value=='PRESS'):
        job.close(C)
        op.report({'INFO'},'已取消，回收本次生成的副本')
        return {'CANCELLED'}
    if e.type=='TIMER' and time.perf_counter()>=job.until:
        return job.advance(op,C)
    if e.type in {'MOUSEMOVE','INBETWEEN_MOUSEMOVE'}:return {'PASS_THROUGH'}
    if e.type=='LEFTMOUSE':
        for a in C.screen.areas:
            if a.type!='VIEW_3D':continue
            for r in a.regions:
                if r.type=='UI' and r.x<=e.mouse_x<r.x+r.width and r.y<=e.mouse_y<r.y+r.height:
                    return {'PASS_THROUGH'}
    return {'RUNNING_MODAL'}

@persistent
def reset(*args):
    from . import checkup
    if active:active.close(bpy.context)
    checkup._reports.clear()

class DAWNINK_OT_cancel_generation(bpy.types.Operator):
    bl_idname='dawn_ink.cancel_generation'
    bl_label='取消生成'
    bl_description='完成当前计算步骤后停止，清理本次产生的副本；也可以按 Esc'
    @classmethod
    def poll(cls,C):return active is not None
    def execute(self,C):
        active.stop=True
        redraw(C)
        return {'FINISHED'}

def draw(l):
    if not active:return False
    box=l.box()
    box.label(text=active.title,icon='TIME')
    box.progress(factor=float(active.value),type='BAR',text='%d%% · %s'%(round(active.value*100),active.label))
    r=box.row()
    r.enabled=not active.stop
    r.operator('dawn_ink.cancel_generation',text='正在收尾…'if active.stop else '取消生成   Esc',icon='CANCEL')
    box.label(text='在当前步骤结束后响应取消')
    return True
classes=(DAWNINK_OT_cancel_generation,)

