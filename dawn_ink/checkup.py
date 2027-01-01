# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only health check. Reports contain text only and expire on file changes."""
import bpy
from collections import Counter
from pathlib import Path
from . import assembly,convert,puppet
_reports={}

class Report:
    def __init__(self):
        self.rows=[];self.counts=Counter();self.seen=set()
        self.summary='';self.motion='';self.roles=''
    def add(self,level,title,hint='',name=''):
        item=(level,title,hint,name)
        if item in self.seen:return
        self.counts[level]+=1;self.seen.add(item)
        if len(self.rows)<120 or level=='ERROR':self.rows.append(item)
    def check(self):
        for level,title,hint,name in self.rows:
            if level=='ERROR':raise ValueError(title+(' · '+hint if hint else ''))
    def publish(self,C):
        key=(C.scene.session_uid,C.active_object.session_uid if C.active_object else 0)
        _reports[key]=self
        if len(_reports)>32:_reports.pop(next(iter(_reports)))
        return self
    def note(self):
        n=self.counts['WARN']+self.counts['ERROR']
        return ' · 体检有 %s 项提示'%n if n else ''

def files(report,src,seen,depth=0):
    if not src or depth>8 or src in seen:return
    seen.add(src)
    tree=src.node_tree
    if not tree:return
    for n in tree.nodes:
        if n.mute or not any(o.is_linked for o in n.outputs):continue
        if n.type=='GROUP' and n.node_tree:
            files(report,n,seen,depth+1)
        if n.type!='TEX_IMAGE':continue
        tex=n.image
        if not tex:
            report.add('WARN','图像节点未指定贴图','在着色器中选择图像',src.name+' / '+n.name)
            continue
        if tex in seen:continue
        seen.add(tex)
        if tex.source!='FILE' or tex.packed_file or not tex.filepath:continue
        try:
            path=bpy.path.abspath(tex.filepath,library=tex.library)
            if path.startswith(('\\\\','//')):continue
            if Path(path).is_file():continue
        except (OSError,ValueError):continue
        report.add('WARN','找不到贴图','文件 › 外部数据 › 查找缺失的文件',src.name+' / '+Path(path).name)

def inspect(C,parts=None,*,plan=None,required=True,publish=True):
    import numpy as np
    info=Report()
    if parts is None:
        try:parts=assembly.group(C)
        except ValueError as exc:
            info.add('ERROR',str(exc),'请选可见网格、骨架或共同父级')
            return (info.publish(C)if publish else info),[]
    parts=list(dict.fromkeys(parts))
    count=sum(len(o.data.vertices)for o in parts)
    if required and count>1800000:info.add('ERROR','对照超过 180 万顶点','仅选择一个角色或事先减面')
    if required and any(not convert.eligible(o) for o in parts):
        info.add('ERROR','包含只读或链接网格','转为本地网格后再生成')
    if not parts:info.add('ERROR','未找到可用网格')
    if info.counts['ERROR']:return (info.publish(C)if publish else info),parts
    meshes={};seen=set()
    valid=0;slots=0;types=Counter()
    for ob in parts:
        mesh=ob.data
        if mesh not in meshes:
            co=np.empty(len(mesh.vertices)*3,dtype=np.float32)
            mesh.vertices.foreach_get('co',co)
            meshes[mesh]=len(co)>0 and np.isfinite(co).all()
        if not meshes[mesh] or not np.isfinite(np.asarray(ob.matrix_world)).all():
            info.add('ERROR','网格坐标异常','检查变换和无效顶点',ob.name)
        elif any(abs(x)<1.e-8 for x in ob.matrix_world.to_scale()):
            info.add('WARN','某个方向缩放为零','检查物体与父级缩放',ob.name)
        for mod in ob.modifiers:
            if mod.type!='ARMATURE':continue
            if not mod.object:
                info.add('WARN','骨架修改器丢失目标','指定对应的骨架物体',ob.name)
                continue
            if not mod.show_render or not mod.show_viewport:
                info.add('WARN','骨架预览或渲染被禁用','检查修改器的显示开关',ob.name)
            if mod.use_vertex_groups and not mod.use_bone_envelopes:
                if not any(mod.object.data.bones.get(v.name)for v in ob.vertex_groups):
                    info.add('WARN','顶点组与骨骼无法匹配','核对蒙皮组名与骨架',ob.name)
        tex=False
        for i,slot in enumerate(ob.material_slots or (None,)):
            slots+=1
            m=slot.material if slot else None
            if convert.managed(m):m=m.get(convert.SOURCE)
            if m:
                files(info,m,seen)
                tex=tex or bool(m.node_tree and any(n.type=='TEX_IMAGE' and n.image and n.outputs[0].is_linked for n in m.node_tree.nodes))
            _,_,why=convert.inspect(m)
            if why:
                info.add('WARN',why+' · 保留原槽','使用单一材质输出或改为本地材质',ob.name+' / '+(m.name if m else str(i+1)))
            else:valid+=1
        if tex and not mesh.uv_layers:info.add('WARN','贴图网格没有 UV','若使用生成坐标，可忽略此项',ob.name)
    if required and not valid:info.add('ERROR','没有可转换的材质槽','检查材质输出并转为本地数据')
    if plan is None and valid:
        plan,_,_=convert.collect(C,parts=parts)
    if plan:
        types.update(t.role for t in plan)
        basic=[t for t in plan if t.role=='GENERAL']
        if basic:info.add('INFO','%d 个槽使用通用材质'%len(basic),'可在材质页更改分类','、'.join(t.src.name if t.src else '无材质'for t in basic[:3]))
        if 'FACE'in types and not types.get('HAIR') and not(C.scene.dawn_ink.bangs_group or C.scene.dawn_ink.bangs_object):
            info.add('INFO','未识别到头发','有刘海时可指定投影网格或顶点组')
        info.roles='脸部 %d · 头发 %d · 通用 %d'%(types['FACE'],types['HAIR'],types['GENERAL'])
    rig,bones=puppet.candidate(parts)
    gap=puppet.identify_gaps(bones)
    s=C.scene.dawn_ink
    if not s.follow_dance or s.figure_mode=='SHAPE':state='立体像素保留静态分件'
    elif rig and not gap:state='已匹配 15 个身体关节'
    elif rig:
        state='人形关节不全，使用静态分件'
        info.add('INFO','缺少 '+'、'.join(gap),'检查骨骼名称和左右侧',rig.name)
    else:state='无独立人形骨架，保留静态分件'
    r=C.scene.render
    info.summary='%d 个网格 · %s 顶点 · %d/%d 个槽可用'%(len(parts),format(count,','),valid,slots)
    info.motion='%s · %g fps'%(state,round(r.fps/r.fps_base,3))
    return (info.publish(C)if publish else info),parts

class DAWNINK_OT_health(bpy.types.Operator):
    bl_idname='dawn_ink.health'
    bl_label='模型体检'
    bl_description='只读检查当前角色的骨架、网格、材质与缺失图像，适用于七种对照的选择范围'
    def execute(self,C):
        report,_=inspect(C)
        self.report({'WARNING'}if report.note()else{'INFO'},(report.summary or '请选择一个模型')+report.note())
        if C.area:C.area.tag_redraw()
        return {'FINISHED'}

class DAWNINK_OT_fold_report(bpy.types.Operator):
    bl_idname='dawn_ink.fold_report'
    bl_label='收起本次体检结果'
    def execute(self,C):
        _reports.pop((C.scene.session_uid,C.active_object.session_uid if C.active_object else 0),None)
        if C.area:C.area.tag_redraw()
        return {'FINISHED'}

def draw(C,l):
    if not C.active_object:return
    info=_reports.get((C.scene.session_uid,C.active_object.session_uid))
    if not info:return
    box=l.box()
    row=box.row(align=True)
    row.label(text='最近体检'+info.note(),icon='ERROR' if info.note()else 'CHECKMARK')
    row.operator('dawn_ink.fold_report',text='',icon='X',emboss=False)
    for msg in (info.summary,info.motion,info.roles):
        if msg:box.label(text=msg)
    rows=sorted(info.rows,key=lambda r:['ERROR','WARN','INFO'].index(r[0]))
    if rows:
        for level,title,hint,name in rows[:(30 if C.scene.dawn_ink.full_health else 3)]:
            part=box.column(align=True)
            part.alert=level=='ERROR'
            part.label(text=title,icon='INFO'if level=='INFO'else'ERROR')
            if name:part.label(text=name)
            if hint:part.label(text=hint,icon='FORWARD')
        if len(rows)>3:box.prop(C.scene.dawn_ink,'full_health',text='展开提示（最多显示 30 条）')
classes=(DAWNINK_OT_health,DAWNINK_OT_fold_report)

