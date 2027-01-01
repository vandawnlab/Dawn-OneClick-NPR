# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender subprocess entry point, never imported to start a job in the editor."""
import sys
import json
import math
import re
import traceback
from pathlib import Path
import bpy
from mathutils import Vector

class Reporter:
    @staticmethod
    def report(level,message):
        print('/'.join(level),message,flush=True)

def initialize():
    parent=Path(__file__).resolve().parent.parent
    sys.path.insert(0,str(parent))
    import importlib
    addon=importlib.import_module(Path(__file__).resolve().parent.name)
    addon.register()
    prefs=bpy.context.preferences
    prefs.filepaths.save_version=0
    prefs.filepaths.file_preview_type='NONE'
    prefs.filepaths.use_auto_save_temporary_files=False
    return addon

def open_asset(file):
    if file.suffix.lower()=='.blend':
        if bpy.ops.wm.open_mainfile(filepath=str(file),load_ui=False,use_scripts=False)!={'FINISHED'}:
            raise ValueError('无法打开 BLEND')
    elif file.suffix.lower() in {'.glb','.gltf','.obj','.fbx'}:
        if __package__:
            from . import formats
        else:
            import importlib
            formats=importlib.import_module(Path(__file__).resolve().parent.name+'.formats')
        bpy.ops.wm.read_homefile(use_empty=True,load_ui=False)
        ext=file.suffix.lower()
        if ext=='.fbx':ok=bpy.ops.import_scene.fbx(filepath=str(file))
        elif ext=='.obj':ok=bpy.ops.wm.obj_import(filepath=str(file))
        else:ok=formats.load_glb(file)
        if ok!={'FINISHED'}:raise ValueError('网格文件导入失败')
    elif file.suffix.lower()=='.pmx':
        bpy.ops.wm.read_homefile(use_empty=True,load_ui=False)
        try:
            if not hasattr(bpy.types,'MMD_TOOLS_OT_import_model'):
                bpy.ops.preferences.addon_enable(module='bl_ext.blender_org.mmd_tools')
            success=bpy.ops.mmd_tools.import_model(filepath=str(file),types={'MESH','ARMATURE','MORPHS'},
                                                    save_log=False,log_level='WARNING')
        except Exception as exc:
            raise ValueError('PMX 导入失败，请检查本机 MMD Tools · '+str(exc)) from exc
        if success!={'FINISHED'}:raise ValueError('PMX 导入未完成')
    else:raise ValueError('不支持的文件类型')
    if bpy.context.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
    sc=bpy.context.scene
    sc.property_unset('dawn_ink')
    sc.compositing_node_group=None
    sc.render.use_sequencer=False
    sc.render.use_compositing=True
    sc.render.use_border=False
    sc.render.use_multiview=False
    sc.render.use_stamp=False
    sc.render.engine='BLENDER_EEVEE'
    sc.eevee.taa_render_samples=9
    sc.render.film_transparent=False
    sc.view_settings.view_transform='Standard'
    sc.view_settings.look='None'
    sc.view_settings.exposure=0.
    sc.view_settings.gamma=1.
    sc.world=bpy.data.worlds.new('DI · 预览背景')
    if not sc.world.node_tree:sc.world.use_nodes=True
    back=sc.world.node_tree.nodes.get('Background')
    back.inputs[0].default_value=(.225,.325,.535,1.)
    back.inputs[1].default_value=.86
    return sc

def frame(sc,objects,cv,close):
    faces=[]
    for obj in objects:
        roles={i for i,s in enumerate(obj.material_slots)
               if cv.managed(s.material) and s.material.get(cv.ROLE)=='FACE'}
        if roles:faces.extend(obj.matrix_world@p.center for p in obj.data.polygons if p.material_index in roles)
    points=faces if close and faces else [o.matrix_world@Vector(p) for o in objects for p in o.bound_box]
    lo=Vector(min(p[i] for p in points) for i in range(3))
    hi=Vector(max(p[i] for p in points) for i in range(3))
    mid=(lo+hi)/2.
    distance=max(.01,max(hi.x-lo.x,hi.z-lo.z))
    scale=distance*(2.24 if close and faces else 1.14)
    cam_data=bpy.data.cameras.new('DI · 预览机位')
    cam=bpy.data.objects.new(cam_data.name,cam_data)
    sc.collection.objects.link(cam)
    cam_data.type='ORTHO'
    cam_data.ortho_scale=scale
    cam_data.clip_start=.001
    cam_data.clip_end=max(100.,scale*50.)
    cam.rotation_euler=(math.pi/2,0.,0.)
    cam.location=Vector((mid.x,lo.y-max(1.2,scale*3.),mid.z+(.042*distance if close and faces else 0.)))
    if not faces and hi.y-lo.y>distance*.88:
        # Long accessories are often edge-on in the front PMX camera.
        view=Vector((.89,-.43,.46)).normalized()
        rot=(-view).to_track_quat('-Z','Y')
        local=[rot.inverted()@(pt-mid) for pt in points]
        cam_data.ortho_scale=2.26*max(max(abs(v.x),abs(v.y)) for v in local)
        cam.location=mid+view*max(1.2,cam_data.ortho_scale*3.)
        cam_data.clip_end=max(100.,cam_data.ortho_scale*50.)
        cam.rotation_euler=rot.to_euler()
    sc.camera=cam
    return bool(close and faces)

def process(addon,root,job,file,i,records):
    cv=addon.operators.convert
    op=bpy.ops.dawn_ink
    sc=open_asset(file)
    s=sc.dawn_ink
    candidates=[obj for obj in bpy.context.visible_objects if cv.eligible(obj) and
                not obj.hide_render and not obj.hide_select and len(obj.data.polygons)]
    if not candidates:raise ValueError('没有可编辑的可见网格')
    bpy.ops.object.select_all(action='DESELECT')
    for ob in candidates:ob.select_set(True)
    objects=[o for o in candidates if o.select_get()]
    if not objects:raise ValueError('没有可选网格')
    main=max(objects,key=lambda obj:len(obj.data.polygons))
    bpy.context.view_layer.objects.active=main
    op.look(style=job['look'])
    if job['multi']:
        addon.studio.create(bpy.context)
    elif not addon.operators.sunlink.resolve(s):
        s.auto_sun=False
    applied=[]
    fallback=[]
    matched=[]
    notes=[]
    for ob in objects:
        path,label=addon.bank.match(ob,records) if records else (None,'未收录')
        if path:
            record=addon.bank.read(path)
            addon.bank.install(bpy.context,Reporter,ob,record,keep=(len(objects)==1))
            matched.append(label)
            applied.append(ob)
        else:
            if label!='未收录':notes.append(ob.name+' · '+label+'，使用默认风格')
            fallback.append(ob)
    if fallback:
        with bpy.context.temp_override(selected_objects=fallback,selected_editable_objects=fallback,
                                       active_object=fallback[0],object=fallback[0]):
            if addon.operators.execute_change(Reporter,bpy.context)!={'FINISHED'}:
                if not applied:raise ValueError('没有能处理的材质槽')
                notes.append('部分网格无法转换')
        applied.extend([ob for ob in fallback if any(cv.managed(slot.material) for slot in ob.material_slots)])
    if not applied:raise ValueError('没有生成材质')
    if len(applied)<len(objects):notes.append('有 %d 个网格未转换'%(len(objects)-len(applied)))
    bpy.context.view_layer.objects.active=main
    size=int(job['size'])
    sc.render.resolution_x=sc.render.resolution_y=size
    sc.render.resolution_percentage=100
    sc.render.pixel_aspect_x=sc.render.pixel_aspect_y=1.
    sc.render.image_settings.file_format='PNG'
    sc.render.image_settings.color_mode='RGB'
    sc.render.image_settings.color_depth='8'
    close=frame(sc,applied,cv,job['portrait'])
    addon.screenink._update(bpy.context)
    stem='%04d-'%i+re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',file.stem).strip('. ')[:52]
    png=root/(stem+'.png')
    sc.render.filepath=str(png)
    if png.exists():raise ValueError('预览文件已存在')
    if bpy.ops.render.render(write_still=True)!={'FINISHED'} or not png.is_file():raise ValueError('预览渲染未完成')
    saved=''
    if job['save']:
        dest=root/(stem+'.blend')
        if dest.exists():raise ValueError('工程文件已存在')
        sc.render.filepath='//renders/'+stem+'-'
        sc.dawn_ink.profile_folder=job['profiles']
        if bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True,copy=True,relative_remap=True)!={'FINISHED'}:
            raise ValueError('工程保存失败')
        saved=dest.name
    return dict(matched=matched,meshes=len(applied),slots=sum(cv.managed(sl.material) for ob in applied for sl in ob.material_slots),
                preview=png.name,project=saved,close=close,notes=notes)

def main():
    root=Path(sys.argv[sys.argv.index('--')+1]).resolve()
    job=json.loads((root/'queue.json').read_text(encoding='utf8'))
    addon=initialize()
    records,_=addon.bank.scan(Path(job['profiles']) if job['profiles'] else None)
    total=len(job['files'])
    result=[]
    def update(message):
        path=root/'status.tmp'
        path.write_text(json.dumps({'status':message,'items':result,'total':total},ensure_ascii=False,indent=2),encoding='utf8')
        path.replace(root/'status.json')
        print(message,flush=True)
    for i,source in enumerate(job['files'],1):
        if (root/'cancel').exists():break
        file=Path(source).resolve()
        update('正在处理 %d / %d · %s'%(i,total,file.stem[:26]))
        try:
            data=process(addon,root,job,file,i,records)
            result.append(dict(file=str(file),ok=True,**data))
        except Exception as exc:
            traceback.print_exc()
            result.append(dict(file=str(file),ok=False,reason=str(exc)))
    successes=sum(it['ok'] for it in result)
    label='已停止' if len(result)<total else '队列完成'
    update('%s · 成功 %d · 失败 %d · 未处理 %d'%(label,successes,len(result)-successes,total-len(result)))

if __name__=='__main__':main()
