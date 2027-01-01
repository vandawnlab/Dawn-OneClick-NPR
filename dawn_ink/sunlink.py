# SPDX-License-Identifier: GPL-3.0-or-later
"""A single key-light resolver for head tracking, hair, shading and live UI."""
import bpy

def candidates(s):
    scene=s.id_data
    if not isinstance(scene,bpy.types.Scene):return []
    layer=bpy.context.view_layer if scene==bpy.context.scene else None
    return [o for o in (layer.objects if layer else scene.objects)
            if o.type=='LIGHT' and o.data and o.data.type=='SUN' and not o.hide_render and not o.hide_viewport]

def is_light(o):
    return bool(o and o.type=='LIGHT' and o.data and o.data.type in {'SUN','AREA','POINT','SPOT'})

def positional(o):
    return is_light(o) and o.data.type!='SUN'

def resolve(s):
    if is_light(s.sun_target):return s.sun_target
    if not s.auto_sun:return None
    choices=candidates(s)
    return choices[0] if len(choices)==1 else None

def bind_paths(tree,bound):
    """Store native driver paths only. EEVEE may localize shader trees repeatedly.
    ID-valued custom properties on such copies can decrement the original users.
    The actual binding is owned by the native target and survives lamp renames.
    """
    data=tree.animation_data
    if not data:return
    by_id={}
    for f in data.drivers:
        for v in f.driver.variables:
            for target in v.targets:
                ob=target.id
                if isinstance(ob,bpy.types.Object) and is_light(ob):
                    by_id.setdefault(ob,(f.data_path,f.array_index))
    for key,ob in bound.items():
        if ob and ob in by_id:
            path,index=by_id[ob]
            tree['_di_bind_'+key]=path
            tree['_di_index_'+key]=int(index)

def binding(tree,key='sun_target'):
    if not tree:return None
    if key=='sun_target':
        nested=tree.nodes.get('DI Studio 05')
        if nested and getattr(nested,'node_tree',None) and nested.node_tree.get('_di_bank'):
            tree=nested.node_tree
    path=tree.get('_di_bind_'+key)
    if path and tree.animation_data:
        f=tree.animation_data.drivers.find(path,index=tree.get('_di_index_'+key,0))
        if f:
            for v in f.driver.variables:
                for t in v.targets:
                    if isinstance(t.id,bpy.types.Object) and is_light(t.id):return t.id
    # Linked legacy assets can be read without editing their libraries.
    return tree.get('_di_'+key) or (tree.get('_di_sun') if key=='sun_target' else None)

@bpy.app.handlers.persistent
def upgrade_shader_links(_unused):
    """Convert old bookkeeping on local Dawn Ink shader groups in memory only."""
    for tree in bpy.data.node_groups:
        if tree.type!='SHADER' or tree.library or not tree.is_editable:continue
        if tree.get('_di_bank')=='05':
            keys=['sun_target','light_fill','light_rim','light_local']
            old={k:tree.get('_di_'+k) for k in keys if '_di_'+k in tree}
            if old:
                bind_paths(tree,old)
                for k in old:del tree['_di_'+k]
        if '_di_track_sun' in tree and '_di_sun' in tree:
            if not tree.nodes.get('DI Studio 05'):bind_paths(tree,{'sun_target':tree.get('_di_sun')})
            del tree['_di_sun']
        if '_di_emote_count' in tree and tree.nodes.get('DI Pose Delta'):
            for k in ('_di_emote_atlas','_di_emote_source'):
                if k in tree:del tree[k]

def current(mat):
    if not mat or not mat.node_tree:return None,None
    node=mat.node_tree.nodes.get('Dawn Ink')
    if not node or not getattr(node,'node_tree',None):return None,None
    tree=node.node_tree
    if '_di_track_sun' not in tree:return None,None
    return bool(tree['_di_track_sun']),binding(tree)

def changed(mat,key):
    live,old_key=current(mat)
    if live is None:return False
    if old_key!=key or live!=bool(key):return True
    if not live:return False
    # v0.4.1 and earlier bound SUN only. A lamp can be retyped in place.
    return bool(mat.node_tree.nodes['Dawn Ink'].node_tree.get('_di_local_key',False))!=positional(key)

class DAWNINK_OT_add_sun(bpy.types.Operator):
    """按面板的光源方向创建太阳灯，保留当前选择。创建后点一次套用画风即可随灯调光"""
    bl_idname='dawn_ink.add_sun'
    bl_label='新建并选定主光'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        if not context.scene or context.mode!='OBJECT' or not context.scene.is_editable:return False
        s=context.scene.dawn_ink
        return not s.sun_target and not candidates(s)
    def execute(self,context):
        from mathutils import Vector
        s=context.scene.dawn_ink
        v=Vector(s.direction)
        if v.length<1e-5:
            self.report({'WARNING'},'请先指定一个有效的光源方向')
            return {'CANCELLED'}
        v.normalize()
        data=bpy.data.lights.new('Dawn Ink · 主光','SUN')
        lamp=None
        try:
            lamp=bpy.data.objects.new('Dawn Ink · 主光',data)
            lamp.rotation_euler=v.to_track_quat('Z','Y').to_euler()
            data.energy=1.7
            data.angle=.174533
            lamp.location=context.scene.cursor.location+v*3.
            context.scene.collection.objects.link(lamp)
            s.sun_target=lamp
            s.sun_controls=True
            self.report({'INFO'},'已添加主光，请点一次套用画风，之后可直接旋转灯光')
        except Exception as exc:
            if lamp:bpy.data.objects.remove(lamp,do_unlink=True)
            if not data.users:bpy.data.lights.remove(data)
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


def _axes(context,key):
    # Use the tracked head plane when available. Undo the current yaw in
    # that plane, so a posed head still receives an exactly frontal test.
    from math import atan2
    from mathutils import Vector,Quaternion
    from . import headframe
    ob=context.active_object
    up=Vector((0,0,1))
    if ob and ob.type=='MESH' and not changed(ob.active_material,key) and current(ob.active_material)[0]:
        ev=ob.evaluated_get(context.evaluated_depsgraph_get())
        flow=ev.data.attributes.get(headframe.FLOW)
        angles=ev.data.attributes.get(headframe.LIGHT)
        if (flow and angles and flow.data_type=='FLOAT_VECTOR' and angles.data_type=='FLOAT_VECTOR'
                and len(flow.data) and len(angles.data)):
            axis=(ev.matrix_world.to_quaternion()@Vector(flow.data[0].vector)).normalized()
            local=Vector(angles.data[0].vector)
            ray=key.matrix_world.to_quaternion()@up
            hor=ray-axis*ray.dot(axis)
            if axis.length>.9 and hor.length>1e-4 and local.x**2+local.y**2>1.e-8:
                return Quaternion(axis,-atan2(local.x,local.y))@hor.normalized(),axis,'头部'
    cam=context.scene.camera
    if cam:
        front=cam.matrix_world.to_quaternion()@up
        front.z=0
        if front.length>1e-4:return front.normalized(),up,'相机'
    return Vector((0,-1,0)),up,'世界 −Y'

def _rotation_name(lamp):
    return {'QUATERNION':'rotation_quaternion','AXIS_ANGLE':'rotation_axis_angle'}.get(lamp.rotation_mode,'rotation_euler')

class DAWNINK_OT_key_test(bpy.types.Operator):
    """将当前太阳灯转到左、正、右三个方向，仰角 32°。优先参考活动角色的头部，再回退到相机或世界 −Y。回原位可恢复首次试灯前的旋转"""
    bl_idname='dawn_ink.key_test'
    bl_label='分方向试灯'
    bl_options={'REGISTER','UNDO'}
    side:bpy.props.EnumProperty(name='方向',items=[
        ('LEFT','左 60°','从人物正面看过去的左侧来光'),
        ('FRONT','正面','从头部正面来光'),
        ('RIGHT','右 60°','从人物正面看过去的右侧来光'),
        ('BACK','回原位','还原这一轮试灯前保存的灯光旋转')])
    @classmethod
    def poll(cls,context):
        return bool(context.scene and context.mode=='OBJECT' and context.scene.is_editable)
    def execute(self,context):
        from math import radians,cos,sin
        from mathutils import Quaternion,Vector
        s=context.scene.dawn_ink
        key=s.trial_key if self.side=='BACK' else resolve(s)
        if not is_light(key) or key.data.type!='SUN' or not key.is_editable:
            self.report({'WARNING'},'请先选择可编辑的太阳灯')
            return {'CANCELLED'}
        if any(key.lock_rotation) or (key.rotation_mode=='QUATERNION' and key.lock_rotations_4d and key.lock_rotation_w):
            self.report({'WARNING'},'太阳灯的旋转已锁定')
            return {'CANCELLED'}
        channel=_rotation_name(key)
        if self.side=='BACK':
            if key.rotation_mode!=s.trial_mode:
                self.report({'WARNING'},'试灯期间改变了旋转模式，请先切回 '+s.trial_mode)
                return {'CANCELLED'}
            count=len(getattr(key,channel))
            setattr(key,channel,tuple(s.trial_rotation)[:count])
            s.trial_key=None
            context.view_layer.update()
            self.report({'INFO'},'已还原 '+key.name+' 的试灯前旋转')
            return {'FINISHED'}
        if any(c.enabled and not c.mute and c.influence>1.e-5 for c in key.constraints):
            self.report({'WARNING'},'主光有活动约束，请直接调整约束目标')
            return {'CANCELLED'}
        if key.animation_data and any(d.data_path==channel for d in key.animation_data.drivers):
            self.report({'WARNING'},'灯光旋转有驱动，请调整对应的控制器')
            return {'CANCELLED'}
        context.view_layer.update()
        front,up,basis=_axes(context,key)
        yaw=radians({'LEFT':-60.,'FRONT':0.,'RIGHT':60.}[self.side])
        alt=radians(32.)
        direction=(Quaternion(up,yaw)@front)*cos(alt)+up*sin(alt)
        target=direction.to_track_quat('Z','Y')
        # Apply only to the rotation channel. Object position, energy,
        # tint and hierarchy must be left alone.
        old=tuple(getattr(key,channel))
        objq=key.matrix_world.to_quaternion()
        if channel=='rotation_euler':rawq=key.rotation_euler.to_quaternion()
        elif channel=='rotation_axis_angle':
            rawq=Quaternion(Vector(old[1:]),old[0]) if Vector(old[1:]).length>1.e-6 else Quaternion()
        else:rawq=key.rotation_quaternion.copy().normalized()
        rot=rawq@objq.inverted()@target
        if channel=='rotation_euler':key.rotation_euler=rot.to_euler(key.rotation_mode,key.rotation_euler)
        elif channel=='rotation_axis_angle':key.rotation_axis_angle=(rot.angle,*rot.axis)
        else:key.rotation_quaternion=rot
        context.view_layer.update()
        actual=key.matrix_world.to_quaternion()@Vector((0,0,1))
        if (actual-direction).length>.002:
            setattr(key,channel,old)
            context.view_layer.update()
            self.report({'WARNING'},'当前灯光变换无法准确试灯，已恢复')
            return {'CANCELLED'}
        if s.trial_key!=key or s.trial_mode!=key.rotation_mode:
            s.trial_key=key
            s.trial_mode=key.rotation_mode
            s.trial_rotation=(*old,0.) if len(old)==3 else old
        self.report({'INFO'},basis+'方向试灯 · 仰角 32°')
        return {'FINISHED'}

