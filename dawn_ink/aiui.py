# SPDX-License-Identifier: GPL-3.0-or-later
"""User-controlled API workflow. No credential fields and no automatic uploads."""
from pathlib import Path
import time,textwrap
import bpy,bpy.utils.previews
from bpy.app.handlers import persistent
from bpy_extras.io_utils import ImportHelper
from . import aicore as core,aiplan as plan,aijobs as jobs,miniview as mv

batch=None
task=None
thumbs=None
message=''
error=False
def note(s='',warning=False):
    global message,error
    message=str(s);error=warning
    mv.redraw()

def clear_icons():
    global thumbs
    if thumbs is not None:
        try:bpy.utils.previews.remove(thumbs)
        except (ValueError,KeyError,ReferenceError):pass
        thumbs=None

@persistent
def unload(*_):
    global task,batch,message,error
    if bpy.app.timers.is_registered(check):bpy.app.timers.unregister(check)
    if task is not None:jobs.stop(task['process'])
    task=None;batch=None;message='';error=False
    clear_icons()

def register():
    bpy.types.WindowManager.dawn_ink_ai=bpy.props.PointerProperty(type=DAWNINK_PG_ai,options={'SKIP_SAVE'})
    if unload not in bpy.app.handlers.load_pre:bpy.app.handlers.load_pre.append(unload)

def unregister():
    unload()
    if unload in bpy.app.handlers.load_pre:bpy.app.handlers.load_pre.remove(unload)
    if hasattr(bpy.types.WindowManager,'dawn_ink_ai'):del bpy.types.WindowManager.dawn_ink_ai

def refresh_icons():
    global thumbs
    clear_icons()
    thumbs=bpy.utils.previews.new()
    for key,path in (('reference',batch['folder']/'reference.png'),('layout',batch['folder']/'layout.png'),('sheet',batch.get('png'))):
        if path and path.is_file():
            try:thumbs.load(key,str(path),'IMAGE')
            except Exception:pass

def thumb(ui,key,scale=5.):
    if thumbs is not None and key in thumbs:ui.template_icon(icon_value=thumbs[key].icon_id,scale=scale)

class DAWNINK_PG_ai(bpy.types.PropertyGroup):
    mode:bpy.props.EnumProperty(name='画稿布局',items=[(k,v,'')for k,v in plan.LABELS.items()],default='TRIO',options={'SKIP_SAVE'})
    model:bpy.props.EnumProperty(name='OpenAI 模型',items=[(k,v,k)for k,v in plan.MODELS.items()],default=next(iter(plan.MODELS)),options={'SKIP_SAVE'})
    quality:bpy.props.EnumProperty(name='质量',items=[('low','低','草稿'),('medium','中','常规'),('high','高','更细致，可能花费更多')],default='medium',options={'SKIP_SAVE'})
    folder:bpy.props.StringProperty(name='保存到',description='空白时使用工程旁的 DawnInk-AI。没有保存过工程时，使用扩展数据目录',subtype='DIR_PATH',options={'SKIP_SAVE'})
    apply_auto:bpy.props.BoolProperty(name='收到画稿后自动建立小人',default=True,options={'SKIP_SAVE'})

class DAWNINK_OT_aiprep(bpy.types.Operator):
    bl_idname='dawn_ink.ai_prepare'
    bl_label='本地预览发送内容'
    bl_description='将所选角色的可见部件统一渲染为六个全身视图与三个脸部特写，并生成排版图。此步不联网'
    @classmethod
    def poll(cls,C):return task is None and C.mode=='OBJECT' and bool(core.selected(C))
    def execute(self,C):
        global batch
        try:
            result=core.prepare(C,C.window_manager.dawn_ink_ai)
            batch=result
            refresh_icons()
            note('参考图和排版已保存在本机。尚未联网。')
        except Exception as exc:
            note(str(exc),True);self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}

def check():
    global task
    if task is None:return None
    if not bpy.app.online_access:
        jobs.stop(task['process']);task=None
        note(jobs.MESSAGE['stopped'],True);return None
    result=jobs.collect(task['process'])
    if result is None:
        mv.redraw();return .45
    job=task;task=None
    status,raw=result
    if status['status']!='ok':
        note(jobs.describe(status),True)
        return None
    try:
        target=core.store_response(batch,job['meta'],status,raw)
    except Exception:
        # Keep the paid response in memory when a destination becomes unavailable.
        batch['pending']=(job['meta'],status,raw)
        note('收到画稿，保存失败。请选择新目录并重新保存，勿重复提交。',True)
        return None
    refresh_icons();note('画稿已保存 · '+target.name)
    if job['auto']:
        C=bpy.context
        try:
            win=next(w for w in C.window_manager.windows if w.as_pointer()==job['window'])
            area=next(a for a in win.screen.areas if a.as_pointer()==job['area'] and a.type=='VIEW_3D')
            with C.temp_override(window=win,area=area):
                if C.mode!='OBJECT':raise ValueError()
                core.verify(C,C.window_manager.dawn_ink_ai,batch)
                bpy.ops.dawn_ink.ai_apply('EXEC_DEFAULT')
        except Exception:note('画稿已保存。视图或角色已切换，请重新选择后点击建立小人。',True)
    return None

class DAWNINK_OT_aisend(bpy.types.Operator):
    bl_idname='dawn_ink.ai_send'
    bl_label='生成多视图画稿'
    bl_description='核对两张图片，确认后发起一次付费请求。不会发送模型文件或场景'
    # Never enable REGISTER/UNDO, last-operation replay must not issue another charge.
    _approved=None
    @classmethod
    def poll(cls,C):
        return bool(C.area and C.area.type=='VIEW_3D' and not bpy.app.background and not task and batch and not batch.get('submitted') and jobs.available() and bpy.app.online_access)
    def invoke(self,C,event):
        try:
            s=C.window_manager.dawn_ink_ai
            core.verify(C,s,batch,True)
            if not thumbs or not all(k in thumbs for k in ('reference','layout')):raise ValueError('预览不可用，请重新生成参考图')
            self._approved=(id(batch),s.model,s.mode,s.quality,s.apply_auto)
            return C.window_manager.invoke_props_dialog(self,width=515,title='确认一次 OpenAI 图像请求',confirm_text='发送两图并生成一张')
        except Exception as exc:
            note(str(exc),True);return {'CANCELLED'}
    def draw(self,C):
        l=self.layout;s=C.window_manager.dawn_ink_ai
        l.label(text=s.model+'  /  '+plan.RESOLUTION+'  /  '+s.quality)
        row=l.row(align=True)
        thumb(row,'reference',10.5);thumb(row,'layout',10.5)
        if batch['info']['traits']:l.label(text='识别特征  '+' · '.join(plan.TRAITS[k][0]for k in batch['info']['traits']))
        l.label(text='仅向 api.openai.com 发送上面两图和插件的绘图指令。')
        l.label(text='输出一张 PNG，按 OpenAI API 独立计费。',icon='INFO')
        l.label(text='确认你有权使用这些图像。已提交的请求可能产生费用。')
        l.label(text='完成前请保持此工程打开。超时不会自动重试。')
    def execute(self,C):
        global task
        s=C.window_manager.dawn_ink_ai
        if not self.poll(C) or self._approved!=(id(batch),s.model,s.mode,s.quality,s.apply_auto):return {'CANCELLED'}
        self._approved=None
        try:
            core.verify(C,s,batch,True)
            meta=dict(model=s.model,quality=s.quality,mode=s.mode,traits=batch['info']['traits'])
            state=jobs.start(meta,batch['boards'])
            batch['submitted']=True
            task=dict(process=state,window=C.window.as_pointer(),area=C.area.as_pointer(),meta=meta,auto=s.apply_auto)
            bpy.app.timers.register(check,first_interval=.3)
            note('正在等待 OpenAI 返回图片。')
        except Exception as exc:
            note(str(exc),True);return {'CANCELLED'}
        return {'FINISHED'}

class DAWNINK_OT_aicancel(bpy.types.Operator):
    bl_idname='dawn_ink.ai_stop'
    bl_label='停止本地等待'
    bl_description='停止正在等待的进程。服务器已接收的请求仍可能收费，画稿可能无法取回'
    @classmethod
    def poll(cls,C):return task is not None
    def invoke(self,C,event):return C.window_manager.invoke_confirm(self,event,message='可能仍会计费且无法取回画稿，确定停止等待？')
    def execute(self,C):
        global task
        if task:
            jobs.stop(task['process']);task=None
            if bpy.app.timers.is_registered(check):bpy.app.timers.unregister(check)
        note(jobs.MESSAGE['stopped'],True)
        return {'FINISHED'}

class DAWNINK_OT_airescue(bpy.types.Operator):
    bl_idname='dawn_ink.ai_rescue'
    bl_label='在新目录保存已收到的画稿'
    @classmethod
    def poll(cls,C):return bool(batch and 'pending'in batch and not task)
    def execute(self,C):
        try:
            import tempfile
            dst=core.location(C.window_manager.dawn_ink_ai.folder)
            batch['folder']=Path(tempfile.mkdtemp(prefix='Ink-save-',dir=str(dst)))
            core.store_response(batch,*batch['pending'])
            del batch['pending'];refresh_icons();note('画稿已保存，可离线建立小人。')
        except Exception:note('仍无法保存，请检查指定的文件夹。',True);return {'CANCELLED'}
        return {'FINISHED'}

class DAWNINK_OT_aiapply(bpy.types.Operator):
    bl_idname='dawn_ink.ai_apply'
    bl_label='用已收画稿建立小人'
    bl_options={'UNDO'}
    @classmethod
    def poll(cls,C):return not task and bool(batch and batch.get('png'))and C.mode=='OBJECT'
    def execute(self,C):
        try:
            ob=core.verify(C,C.window_manager.dawn_ink_ai,batch)
            roots,count=core.construct(C,batch['png'],batch['mode'],ob,batch['last'])
            note('已完成 %d 款 · 共 %d 个视角。'%(len(roots),count))
            self.report({'INFO'},message)
        except Exception as exc:
            note('画稿已保留。'+str(exc),True);self.report({'WARNING'},message);return {'CANCELLED'}
        return {'FINISHED'}

class DAWNINK_OT_aiimport(bpy.types.Operator,ImportHelper):
    bl_idname='dawn_ink.ai_import'
    bl_label='载入本地多视图 PNG'
    bl_description='使用当前所选布局建立立体小人。无需密钥、不会上传'
    bl_options={'UNDO'}
    filename_ext='.png'
    filter_glob:bpy.props.StringProperty(default='*.png',options={'HIDDEN'})
    @classmethod
    def poll(cls,C):return task is None and C.mode=='OBJECT'
    def draw(self,C):self.layout.prop(C.window_manager.dawn_ink_ai,'mode')
    def execute(self,C):
        try:
            mode=C.window_manager.dawn_ink_ai.mode
            ob=core.selected(C)
            if ob and ob.type=='MESH' and len(ob.data.vertices)<32 and not ob.find_armature():ob=None
            roots,count=core.construct(C,Path(bpy.path.abspath(self.filepath)),mode,ob)
            note('已从本机 PNG 建立 %d 款 · %d 个视角。'%(len(roots),count))
            self.report({'INFO'},message)
        except Exception as exc:
            note(str(exc),True);self.report({'WARNING'},message);return {'CANCELLED'}
        return {'FINISHED'}

class DAWNINK_OT_aifolder(bpy.types.Operator):
    bl_idname='dawn_ink.ai_folder'
    bl_label='查看本机文件与绘图指令'
    @classmethod
    def poll(cls,C):return bool(batch)
    def execute(self,C):
        p=batch['folder']
        if not p.is_dir():return {'CANCELLED'}
        return bpy.ops.wm.path_open(filepath=str(p))

def lines(box,t,icon='NONE'):
    for j,text in enumerate(textwrap.wrap(str(t),width=19,break_long_words=True)):
        box.label(text=text,icon=icon if j==0 else 'NONE')

def draw(ui,C):
    s=C.window_manager.dawn_ink_ai
    head=ui.row(align=True)
    head.label(text='OpenAI · 多视图转立体',icon='IMAGE_DATA')
    if mv.is_on(C.area):head.operator('dawn_ink.mini_view',text='退出预览').action='OFF'
    panel=ui.column()
    panel.enabled=not task
    panel.prop(C.scene.dawn_ink,'auto_parts')
    panel.label(text='人形多视图 · 其他模型用「小人」保留原形',icon='INFO')
    panel.prop(s,'mode',text='')
    panel.prop(s,'folder',text='保存')
    row=panel.row()
    row.enabled=not(batch and 'pending'in batch)
    row.operator('dawn_ink.ai_prepare',icon='RESTRICT_RENDER_OFF')
    if batch:
        b=ui.box()
        b.label(text='本机预览 · '+batch['name'][:20])
        b.label(text='参考范围 · %d 个网格'%batch.get('count',1),icon='MESH_DATA')
        traits=batch['info']['traits']
        for i in range(0,len(traits),4):b.label(text=' · '.join(plan.TRAITS[k][0] for k in traits[i:i+4]),icon='VIEWZOOM')
        row=b.row(align=True);thumb(row,'reference');thumb(row,'layout')
        b.operator('dawn_ink.ai_folder',icon='FILE_FOLDER')
        if batch.get('png'):
            thumb(b,'sheet',10.)
            b.operator('dawn_ink.ai_apply',icon='MESH_CUBE')
        if 'pending'in batch:b.operator('dawn_ink.ai_rescue')
    if task:
        box=ui.box();box.label(text='等待画稿 · %d 秒'%int(time.monotonic()-task['process']['start']),icon='TIME')
        box.operator('dawn_ink.ai_stop',icon='CANCEL')
    else:
        b=ui.box()
        b.prop(s,'model',text='模型');b.prop(s,'quality',text='质量');b.prop(s,'apply_auto')
        exists=jobs.available()
        b.label(text='密钥变量已就绪' if exists else '未读取到 OPENAI_API_KEY',icon='CHECKMARK' if exists else 'INFO')
        if not bpy.app.online_access:b.label(text='Blender 当前禁用联网',icon='INFO')
        b.label(text='一次请求一张图 · API 单独计费')
        row=b.row();row.scale_y=1.3
        row.operator('dawn_ink.ai_send',text='确认图片并发送…',icon='URL')
        if batch and batch['submitted']:lines(b,'如需重新提交，请先刷新本地预览。')
    if message:
        box=ui.box();box.alert=error;lines(box,message)
    b=ui.box()
    b.label(text='已有多视图画稿 · 本地转换')
    b.operator('dawn_ink.ai_import',icon='IMPORT')
    if s.mode=='TRIO':
        b.label(text='依次为校园、团子、精绘三行')
        b.label(text='0°  /  45°  /  90°  /  180°  /  315°')
    else:
        b.label(text='第一行   0°  /  45°  /  90°')
        b.label(text='第二行   180°  /  270°  /  315°')

classes=(DAWNINK_PG_ai,DAWNINK_OT_aiprep,DAWNINK_OT_aisend,DAWNINK_OT_aicancel,DAWNINK_OT_airescue,
         DAWNINK_OT_aiapply,DAWNINK_OT_aiimport,DAWNINK_OT_aifolder)
