# SPDX-License-Identifier: GPL-3.0-or-later
"""Use the same glTF import path for the sidebar and background jobs."""
import bpy
from pathlib import Path
from bpy_extras.io_utils import ImportHelper

def load_glb(path):
    if Path(path).suffix.lower() not in {'.glb','.gltf'}:
        raise ValueError('请选 GLB 或 glTF 文件')
    # Guessing the original bind pose in a retargeted rig can move a neutral
    # vertex thousands of metres away from its own parent. Keep file transforms.
    return bpy.ops.import_scene.gltf(filepath=str(path),guess_original_bind_pose=False)

class DAWNINK_OT_glb(bpy.types.Operator,ImportHelper):
    bl_idname='dawn_ink.import_glb'
    bl_label='导入 GLB / glTF'
    bl_description='导入到当前场景，采用文件绑定，关闭原始绑定姿势猜测。不修改原文件'
    bl_options={'REGISTER','UNDO'}
    filter_glob:bpy.props.StringProperty(default='*.glb;*.gltf',options={'HIDDEN'})
    @classmethod
    def poll(cls,C):return C.mode=='OBJECT'
    def execute(self,C):
        try:
            if load_glb(bpy.path.abspath(self.filepath))!={'FINISHED'}:return {'CANCELLED'}
            meshes=[o for o in C.selected_objects if o.type=='MESH' and not o.hide_render and o.visible_get()]
            if meshes:C.view_layer.objects.active=max(meshes,key=lambda o:len(o.data.vertices))
            self.report({'INFO'},f'导入完成 · {len(meshes)} 个所选网格')
            return {'FINISHED'}
        except Exception as e:
            self.report({'WARNING'},str(e));return {'CANCELLED'}
classes=(DAWNINK_OT_glb,)
