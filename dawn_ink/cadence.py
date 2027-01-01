# SPDX-License-Identifier: GPL-3.0-or-later
"""Export held drawings as numbered PNGs. No strip, keyframe, fps or step edits."""
import bpy,shutil,tempfile,time
from pathlib import Path
class DAWNINK_OT_cadence(bpy.types.Operator):
    """在所选目录中新建专用文件夹，按场景帧范围输出连续 PNG。Esc 可在两次渲染之间停止"""
    bl_idname='dawn_ink.cadence'
    bl_label='导出抽帧 PNG 序列'
    directory:bpy.props.StringProperty(name='输出目录',subtype='DIR_PATH')
    _timer=None
    @classmethod
    def poll(cls,context):
        return context.scene and context.scene.render.engine in {'CYCLES','BLENDER_EEVEE'} and not bpy.app.is_job_running('RENDER')
    def invoke(self,context,event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}
    def _restore(self,context):
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer=None
            context.window_manager.progress_end()
        sc=self._scene
        sc.frame_set(self._original,subframe=self._subframe)
    def cancel(self,context):
        if hasattr(self,'_scene'):self._restore(context)
    def _step(self,context):
        sc=self._scene
        if context.scene!=sc:raise RuntimeError('活动场景已切换')
        sc.frame_set(self._frame)
        if bpy.ops.render.render(write_still=False,scene=sc.name)!={'FINISHED'}:
            raise RuntimeError('渲染已停止')
        path=self._dir/f'{self._frame:06d}.png'
        settings=sc.render.image_settings
        fmt,mode,depth=settings.file_format,settings.color_mode,settings.color_depth
        try:
            settings.file_format='PNG'
            bpy.data.images['Render Result'].save_render(str(path),scene=sc)
        finally:
            settings.file_format=fmt
            settings.color_mode=mode
            settings.color_depth=depth
        for j in range(self._frame+1,min(self._frame+self._hold,self._end+1)):
            dest=path.with_name(f'{j:06d}.png')
            with path.open('rb') as src,dest.open('xb') as out:shutil.copyfileobj(src,out)
        self._frame+=self._hold
        if self._timer:context.window_manager.progress_update(min(self._frame,self._end+1))
    def _done(self,context,state,error=None):
        self._restore(context)
        if error:self.report({'WARNING'},str(error)+' · 已有文件保留在 '+str(self._dir))
        else:self.report({'INFO'},'序列已保存到 '+str(self._dir))
        return {state}
    def modal(self,context,event):
        if event.type=='ESC':return self._done(context,'CANCELLED','提前结束')
        # Blender 5.2 exposes TIMER events without a timer identity. Bound the
        # render rate with a monotonic deadline, even when other timers also fire.
        if event.type=='TIMER' and self._timer is not None and time.perf_counter()>=self._due:
            try:
                self._step(context)
            except Exception as exc:return self._done(context,'CANCELLED',exc)
            if self._frame>self._end:return self._done(context,'FINISHED')
            self._due=time.perf_counter()+.06
        return {'RUNNING_MODAL'}
    def execute(self,context):
        sc=context.scene
        if not sc.camera or not self.directory:
            self.report({'WARNING'},'需要活动相机和有效输出目录')
            return {'CANCELLED'}
        root=Path(bpy.path.abspath(self.directory))
        if not root.is_dir():
            self.report({'WARNING'},'请选择已有目录')
            return {'CANCELLED'}
        try:self._dir=Path(tempfile.mkdtemp(prefix='Dawn-Ink-',dir=str(root)))
        except OSError as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        self._scene=sc
        self._original,self._subframe=sc.frame_current,sc.frame_subframe
        self._frame,self._end=sc.frame_start,sc.frame_end
        self._hold=int(sc.dawn_ink.cadence)
        if bpy.app.background:
            try:
                while self._frame<=self._end:self._step(context)
            except Exception as exc:return self._done(context,'CANCELLED',exc)
            return self._done(context,'FINISHED')
        wm=context.window_manager
        self._due=time.perf_counter()+.1
        self._timer=wm.event_timer_add(.12,window=context.window)
        wm.progress_begin(self._frame,self._end+1)
        wm.modal_handler_add(self)
        return {'RUNNING_MODAL'}
