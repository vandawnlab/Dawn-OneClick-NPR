# SPDX-License-Identifier: GPL-3.0-or-later
"""Artist overrides for single hair maps, in the source UV layout."""
import bpy,struct,base64
import numpy as np
from pathlib import Path
from bpy_extras.io_utils import ExportHelper,ImportHelper
from . import reflow,lift,sdf2,bank

def selected(ob):
    groups={tree.get('_di_lock_tag'):tree for tree in reflow.channels(ob)}
    if not groups:raise ValueError('请先应用画风并成功分离亮纹')
    if len(groups)==1:return next(iter(groups.values()))
    mat=ob.active_material
    root=mat.node_tree.nodes.get('Dawn Ink') if mat and mat.node_tree else None
    group=getattr(root,'node_tree',None)
    if not group or group.get('_di_lock_tag') not in groups:
        raise ValueError('多张发色图，请先选中目标头发材质槽')
    return group

def extract(tree):
    key=tree['_di_lock_tag']+'uv'
    uv=next((n.image for n in tree.nodes if n.type=='TEX_IMAGE' and n.image and n.image.get('_di_lock_id')==key),None)
    if uv is None:raise ValueError('亮纹原图已丢失，请更新材质')
    raw=reflow.load_pixels(uv)
    gate=(lift.luma(raw[:,:,:3])>1.e-6).astype(np.float32)
    if not gate.any():raise ValueError('没有可编辑的原画亮纹')
    raw[:,:,:3]=gate[:,:,None]
    return sdf2.encode_png(raw)

def load(raw,tree):
    if len(raw)<33 or not raw.startswith(b'\x89PNG\r\n\x1a\n') or raw[12:16]!=b'IHDR':
        raise ValueError('请选择有效的 PNG 遮罩')
    w,h=struct.unpack('>II',raw[16:24])
    if min(w,h)<24 or max(w,h)>4096:raise ValueError('遮罩边长需介于 24 与 4096 像素之间')
    data=dict(format='png',pixels=base64.b64encode(raw).decode('ascii'),space='Non-Color')
    if tree and tree.get('_di_source_id'):data['guide_for']=tree.get('_di_source_id')
    img=bank.read_image(data)
    if img.name.startswith('DI-map-'):img.name='DI · 原画微调 / '+img['_di_map_key'][:7]
    return img

def fail(self,exc):
    self.report({'WARNING'},str(exc)[:128])
    return {'CANCELLED'}

class DAWNINK_OT_make_guide(bpy.types.Operator):
    """从当前亮纹生成可编辑的非彩色副本。涂黑保护区域，更新材质后生效"""
    bl_idname='dawn_ink.make_guide'
    bl_label='生成微调图'
    bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        s=context.scene.dawn_ink
        try:
            tree=selected(context.active_object)
            s.trace_guide=load(extract(tree),tree)
            s.trace_mode='CUT'
            self.report({'INFO'},'已打包独立黑白图。请在图像编辑器选择 '+s.trace_guide.name)
            return {'FINISHED'}
        except Exception as e:return fail(self,e)

class DAWNINK_OT_export_guide(bpy.types.Operator,ExportHelper):
    """导出自动提取的黑白图。源贴图和已有文件不会被改写"""
    bl_label='导出原画亮纹'
    bl_idname='dawn_ink.export_guide'
    filename_ext='.png'
    filter_glob:bpy.props.StringProperty(default='*.png',options={'HIDDEN'})
    def invoke(self,context,event):
        self.filepath='//Dawn-Ink-Hair.png'
        return ExportHelper.invoke(self,context,event)
    def execute(self,context):
        try:
            raw=extract(selected(context.active_object))
            path=Path(bpy.path.abspath(self.filepath))
            if path.suffix.lower()!='.png':raise ValueError('请输入 PNG 文件名')
            with path.open('xb') as f:f.write(raw)
            self.report({'INFO'},'已导出独立亮纹图 · '+path.name)
            return {'FINISHED'}
        except FileExistsError:return fail(self,'文件已存在，请另取文件名')
        except Exception as e:return fail(self,e)

class DAWNINK_OT_read_guide(bpy.types.Operator,ImportHelper):
    """按非彩色方式导入一张 PNG 遮罩，打包到当前工程。微调只保护，遮罩可重新指定高光位置"""
    bl_label='导入亮纹图'
    bl_idname='dawn_ink.read_guide'
    bl_options={'REGISTER','UNDO'}
    filename_ext='.png'
    filter_glob:bpy.props.StringProperty(default='*.png',options={'HIDDEN'})
    def execute(self,context):
        try:
            s=context.scene.dawn_ink
            path=Path(bpy.path.abspath(self.filepath))
            if path.stat().st_size>16*1024*1024:raise ValueError('PNG 遮罩最大 16 MB')
            ob=context.active_object
            group=selected(ob) if next(reflow.channels(ob),None) else None
            img=load(path.read_bytes(),group)
            s.trace_guide=img
            if s.trace_mode not in {'MASK','CUT'}:s.trace_mode='CUT'
            self.report({'INFO'},'已打包 · 更新材质后生效')
            return {'FINISHED'}
        except Exception as e:return fail(self,e)
classes=(DAWNINK_OT_make_guide,DAWNINK_OT_export_guide,DAWNINK_OT_read_guide)
