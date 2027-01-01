# SPDX-License-Identifier: GPL-3.0-or-later
"""Non-destructive brush over the deformed main face, ignoring occluding hair."""
import bpy
import math
from mathutils import Vector,geometry
from mathutils.bvhtree import BVHTree
from . import sdf2,headframe,tune,normals,operators

def target(ob):
    mod=normals.modifier(ob) if ob and ob.type=='MESH' else None
    return mod.node_group.get('_di_sdf_image') if mod else None

def bindings(ob):
    img=target(ob)
    if not img or not img.get('_di_dual'):raise ValueError('先给主脸套用 SDF 2.0')
    groups={n.id_data for kind,_,n,_ in tune.nodes(ob) if kind=='FACE'}
    frame=normals.modifier(ob).node_group
    if frame.users>1:
        raise ValueError('角色共用了头部节点。请单选并重新套用画风')
    for other in bpy.data.objects:
        if other==ob or other.type!='MESH':continue
        if any(n.id_data in groups for kind,_,n,_ in tune.nodes(other) if kind=='FACE'):
            raise ValueError('角色共用了材质。请单选并重新套用画风')
    nodes=[n for g in groups for n in g.nodes if n.type=='TEX_IMAGE' and n.image==img]
    if not nodes:raise ValueError('当前分色没有关联此图。请重新套用 SDF 2.0')
    return frame,nodes

def bind(refs,image):
    frame,nodes=refs
    for node in nodes:
        node.image=image
        node.id_data['_di_face_id']=image.get('_di_fit','preview')
    frame['_di_sdf_image']=image
    frame['_di_fit']=image.get('_di_fit','preview')

def data_row(s,u,v,invert=False,erase=False):
    clamp=lambda a:round(max(0.,min(1.,float(a))),6)
    return [clamp(u),clamp(v),s.brush_channel,round(s.brush_radius,6),
            round(s.brush_power*(-1 if invert else 1),6),int(s.brush_erase or erase)]

def apply(ob,rows,clear=False):
    img=target(ob)
    refs=bindings(ob)
    base=img.get('_di_base',img)
    ops=[] if clear else sdf2.strokes(img)
    result=sdf2.finish(base,sdf2.checked(ops+rows))
    bind(refs,result)
    return result

class Projection:
    def __init__(self,context,ob):
        obj=ob.evaluated_get(context.evaluated_depsgraph_get())
        mesh=obj.data
        primary=normals.modifier(ob).node_group.get('_di_fit_slot')
        uv=mesh.attributes.get(headframe.UV)
        if not uv or primary is None:raise ValueError('没有激活面部投影')
        triangles=[tuple(t.vertices) for t in mesh.loop_triangles if t.material_index==primary]
        if not triangles:raise ValueError('找不到主脸三角面')
        vids=sorted({i for tri in triangles for i in tri})
        indices={i:k for k,i in enumerate(vids)}
        self.points=[obj.matrix_world@mesh.vertices[i].co for i in vids]
        self.coords=[uv.data[i].vector.copy() for i in vids]
        self.tris=[[indices[i] for i in tri] for tri in triangles]
        self.tree=BVHTree.FromPolygons(self.points,self.tris,all_triangles=True)
        self.dy=next((node.inputs[keys.index('sdf_y')].default_value for kind,_,node,keys in tune.nodes(ob)
                       if kind=='FACE' and 'sdf_y' in keys),0.)
    def hit(self,origin,direction):
        loc,_,idx,_=self.tree.ray_cast(origin,direction)
        if loc is None:return None
        tri=self.tris[idx]
        x,y,_=geometry.barycentric_transform(loc,*(self.points[i] for i in tri),*(self.coords[i] for i in tri))
        y-=self.dy
        return (x,y) if 0.<=x<=1. and 0.<=y<=1. else None

class DAWNINK_OT_sdf_stamp(bpy.types.Operator):
    """在头部投影的精确坐标落一笔，或清空当前角色的全部手修层"""
    bl_idname='dawn_ink.sdf_stamp'
    bl_label='修改脸影'
    bl_options={'REGISTER','UNDO'}
    u:bpy.props.FloatProperty(name='横向',min=0,max=1,default=.5)
    v:bpy.props.FloatProperty(name='纵向',min=0,max=1,default=.35)
    clear:bpy.props.BoolProperty(name='清空修订',default=False)
    @classmethod
    def poll(cls,context):
        img=target(context.active_object)
        return bool(context.mode=='OBJECT' and img and img.get('_di_dual'))
    def execute(self,context):
        try:
            s=context.scene.dawn_ink
            apply(context.active_object,[] if self.clear else [data_row(s,self.u,self.v)],self.clear)
            return {'FINISHED'}
        except Exception as exc:
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}

class DAWNINK_OT_paint_face(bpy.types.Operator):
    """左键在角色脸上画，Ctrl 反向，Shift 擦除，回车确定，Esc 放弃。按下时锁定当前头部姿势"""
    bl_idname='dawn_ink.paint_face'
    bl_label='在模型上修脸影'
    bl_options={'UNDO','BLOCKING'}
    @classmethod
    def poll(cls,context):
        return bool(context.area and context.area.type=='VIEW_3D' and DAWNINK_OT_sdf_stamp.poll(context))
    def invoke(self,context,event):
        self.temp=None
        self.area=context.area
        self.region=next((r for r in self.area.regions if r.type=='WINDOW'),None)
        if not self.region or not context.space_data.region_3d:return {'CANCELLED'}
        self.rv=context.space_data.region_3d
        self.ob=context.active_object
        self.old=target(self.ob)
        self.started=False
        try:
            self.refs=bindings(self.ob)
            self.project=Projection(context,self.ob)
            self.ops=sdf2.strokes(self.old)
            self.startlen=len(self.ops)
            self.base=self.old.get('_di_base',self.old)
            self.original=sdf2.pixels(self.base)
            self.buf=self.original.copy()
            for row in self.ops:sdf2.stamp(self.buf,self.original,row)
            self.temp=sdf2.new_image('DI · 预览笔触',self.buf)
            bind(self.refs,self.temp)
            self.drag=False
            self.prev=None
            context.window.cursor_modal_set('PAINT_BRUSH')
            self.started=True
            self.area.header_text_set('脸影修订   左键画  /  Ctrl 反向  /  Shift 擦除  /  Enter 保存  /  Esc 取消')
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        except Exception as exc:
            self.cancel(context)
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}
    def close(self,context,result):
        if self.temp:
            bind(self.refs,result)
            bpy.data.images.remove(self.temp)
            self.temp=None
        if self.started:
            context.window.cursor_modal_restore()
            self.area.header_text_set(None)
            self.area.tag_redraw()
            self.started=False
    def cancel(self,context):
        self.close(context,self.old)
    def draw_point(self,context,event):
        from bpy_extras.view3d_utils import region_2d_to_origin_3d,region_2d_to_vector_3d
        point=event.mouse_x-self.region.x,event.mouse_y-self.region.y
        if not (0<=point[0]<self.region.width and 0<=point[1]<self.region.height):return
        uv=self.project.hit(region_2d_to_origin_3d(self.region,self.rv,point,clamp=1000.),
                            region_2d_to_vector_3d(self.region,self.rv,point))
        if uv is None:
            self.prev=None
            return
        s=context.scene.dawn_ink
        count=1
        if self.prev:
            d=math.dist(uv,self.prev)
            if d<s.brush_radius*.23:return
            if d<.16:count=min(32,math.ceil(d/(s.brush_radius*.35)))
        u,v=self.prev or uv
        for i in range(1,count+1):
            if len(self.ops)>=sdf2.MAX_STROKES:raise ValueError('笔触数量达到本层上限')
            row=data_row(s,u+(uv[0]-u)*i/count,v+(uv[1]-v)*i/count,event.ctrl,event.shift)
            sdf2.stamp(self.buf,self.original,row)
            self.ops.append(row)
        self.prev=uv
        self.temp.pixels.foreach_set(self.buf.ravel())
        self.temp.update()
        self.area.tag_redraw()
    def modal(self,context,event):
        try:
            if event.type in {'ESC','RIGHTMOUSE'} or context.active_object!=self.ob:
                self.cancel(context)
                return {'CANCELLED'}
            if event.type in {'RET','NUMPAD_ENTER'} and event.value=='PRESS':
                self.close(context,sdf2.finish(self.base,self.ops,self.buf) if len(self.ops)>self.startlen else self.old)
                self.report({'INFO'},'手修层已保存 · %d 个采样点'%len(self.ops))
                return {'FINISHED'}
            if event.type=='LEFTMOUSE':
                self.drag=event.value=='PRESS'
                self.prev=None
            if self.drag and event.type in {'LEFTMOUSE','MOUSEMOVE'}:self.draw_point(context,event)
            return {'RUNNING_MODAL'}
        except Exception as exc:
            self.cancel(context)
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}

classes=(DAWNINK_OT_sdf_stamp,DAWNINK_OT_paint_face)
