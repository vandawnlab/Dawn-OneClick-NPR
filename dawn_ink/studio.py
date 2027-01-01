# SPDX-License-Identifier: GPL-3.0-or-later
"""Four explicit art-directed lights. All live state uses Blender native drivers."""
import math
import bpy
from mathutils import Vector
from . import sunlink,portrait,headframe
from .shaders import new,put
ROLES=(('sun_target','主光'),('light_fill','补光'),('light_rim','轮廓光'),('light_local','局部光'))
DEFAULTS={
    'sun_target':('SUN',2.0,(1.,.94,.91),-51.,33.),
    'light_fill':('SUN',.39,(.59,.75,1.),68.,17.),
    'light_rim':('SUN',2.30,(.70,.85,1.),132.,18.),
    'light_local':('POINT',1.22,(1.,.49,.36),-68.,-9.)
}

def lamps(s):
    return {prop:(sunlink.resolve(s) if prop=='sun_target' else getattr(s,prop)) for prop,_ in ROLES}

def validate(s):
    bound=lamps(s)
    if not bound['sun_target']:return '请指定主光，或先创建四灯布光'
    assigned=[o for o in bound.values() if o]
    if len(set(assigned))!=len(assigned):return '同一盏灯只需绑定一次，请移除重复灯位'
    if any(not sunlink.is_light(o) or o.name not in s.id_data.objects for o in assigned):
        return '请绑定当前场景里的灯光'
    return ''

def aim(ob):
    if not ob or ob.type!='MESH':return Vector((0.,0.,1.45)),1.
    corners=[ob.matrix_world@Vector(x) for x in ob.bound_box]
    center=sum(corners,Vector())/8.
    h=max(.01,max(v.z for v in corners)-min(v.z for v in corners))
    from . import convert,profiles
    # A face bounding box also works for bust-only models and unusual scales.
    slots=[]
    for i,slot in enumerate(ob.material_slots):
        m=slot.material
        if not m:continue
        role=m.get(convert.ROLE) if convert.managed(m) else profiles.classify(ob,m,convert.inspect(m)[0])
        if role=='FACE':slots.append(i)
    positions=[ob.matrix_world@p.center for p in ob.data.polygons if p.material_index in slots]
    if positions:
        lo=Vector(min(a[i] for a in positions) for i in range(3))
        hi=Vector(max(a[i] for a in positions) for i in range(3))
        return (lo+hi)/2.,max(.03,(hi.z-lo.z)/.17)
    return center,h/1.65

def create(context):
    sc=context.scene
    s=sc.dawn_ink
    focus,scale=aim(context.active_object)
    if s.auto_parts and s.scope=='ALL':
        from . import assembly
        try:parts=assembly.group(context)
        except ValueError:parts=[]
        if len(parts)>1:
            lo,hi=assembly.bounds(parts)
            focus=(lo+hi)*.5
            scale=max(.01,max(hi-lo)/1.65)
        elif parts:focus,scale=aim(parts[0])
    prev=lamps(s)
    original={name:getattr(s,name) for name,_ in ROLES}
    made=[]
    try:
        for prop,title in ROLES:
            lamp=prev[prop]
            if lamp and lamp.name in sc.objects:
                setattr(s,prop,lamp)
                continue
            lamp=next((o for o in sc.objects if o.get('_di_studio')==prop and sunlink.is_light(o)),None)
            if not lamp:
                kind,power,color,yaw,pitch=DEFAULTS[prop]
                data=bpy.data.lights.new('Dawn Ink · '+title,kind)
                data.energy=power if kind=='SUN' else power*scale**2
                data.color=color
                if kind=='SUN':data.angle=math.radians(12)
                else:data.shadow_soft_size=.12*scale
                lamp=bpy.data.objects.new(data.name,data)
                made.append(lamp)
                sc.collection.objects.link(lamp)
                lamp['_di_studio']=prop
                lamp.rotation_euler=(math.radians(90-pitch),0.,math.radians(yaw))
                lamp.location=focus+(lamp.rotation_euler.to_matrix()@Vector((0,0,1)))*scale*(1.15 if kind=='SUN' else .42)
            setattr(s,prop,lamp)
        error=validate(s)
        if error:raise ValueError(error)
        s.lighting='MULTI'
    except Exception:
        for prop,val in original.items():setattr(s,prop,val)
        for ob in made:
            data=ob.data
            bpy.data.objects.remove(ob,do_unlink=True)
            if not data.users:bpy.data.lights.remove(data)
        raise
    return len(made)

class DAWNINK_OT_studio(bpy.types.Operator):
    """复用已选灯光，为空灯位创建灯具。保留当前物体选择和已有灯光数值"""
    bl_idname='dawn_ink.studio'
    bl_label='补全四灯布光'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        return bool(context.scene and context.mode=='OBJECT' and context.scene.is_editable)
    def execute(self,context):
        try:
            count=create(context)
            self.report({'INFO'},'新增 %d 盏灯，套用画风后实时跟随'%count)
            return {'FINISHED'}
        except Exception as exc:
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}

classes=(DAWNINK_OT_studio,)

def drive(socket,ob,path='',channel=''):
    d=socket.driver_add('default_value').driver
    d.type='AVERAGE'
    var=d.variables.new()
    if channel:
        var.type='TRANSFORMS'
        tgt=var.targets[0]
        tgt.id=ob
        tgt.transform_type=channel
        tgt.transform_space='WORLD_SPACE'
        if channel.startswith('ROT'):tgt.rotation_mode='XYZ'
    else:
        var.type='SINGLE_PROP'
        tgt=var.targets[0]
        tgt.id=ob
        tgt.data_path=path

def build(s):
    """Share one set of drivers across all materials created in this conversion."""
    issue=validate(s)
    if issue:raise ValueError(issue)
    g=bpy.data.node_groups.new('Dawn Ink · 摄影棚灯光','ShaderNodeTree')
    try:
        g['_di_bank']='05'
        bound=lamps(s)
        out=new(g,'NodeGroupOutput',1700,0)
        for i,(prop,title) in enumerate(ROLES):
            ob=bound[prop]
            if ob is None:continue
            g['_di_type_'+prop]=ob.data.type
            p=portrait.Graph(g,-2200,3700-2800*i)
            m,v=p.math,p.vec
            def triple(label,channel=''):
                n=p.node('ShaderNodeCombineXYZ',title+' · '+label)
                for j,letter in enumerate('XYZ'):
                    drive(n.inputs[j],ob,channel=channel+letter) if channel else drive(n.inputs[j],ob,'data.color[%d]'%j)
                return n.outputs[0]
            def number(label,path):
                n=p.node('ShaderNodeValue',title+' · '+label)
                drive(n.outputs[0],ob,path)
                return n.outputs[0]
            def axis():
                rotation=triple('世界旋转','ROT_')
                n=p.node('ShaderNodeVectorRotate',title+' · 方向')
                n.rotation_type='EULER_XYZ'
                n.inputs['Vector'].default_value=(0,0,1)
                put(g,n.inputs['Rotation'],rotation)
                return n.outputs[0]
            rgb=triple('灯色')
            power=m('MAXIMUM',0.,number('能量','data.energy'))
            power=m('MULTIPLY',power,m('SUBTRACT',1.,number('渲染禁用','hide_render')))
            if ob.data.type=='SUN':
                direction=axis()
                strength=m('MULTIPLY',power,.5,'太阳强度')
            else:
                pos=triple('世界位置','LOC_')
                point=p.node('ShaderNodeNewGeometry','表面位置').outputs['Position']
                delta=v('SUBTRACT',pos,point)
                direction=v('NORMALIZE',delta)
                sq=v('DOT_PRODUCT',delta,delta)
                strength=m('DIVIDE',power,m('ADD',.35,m('MULTIPLY',sq,28.)),'平滑距离衰减')
                if ob.data.type in {'SPOT','AREA'}:
                    dot=v('DOT_PRODUCT',axis(),direction)
                    if ob.data.type=='SPOT':
                        half=m('MULTIPLY',number('光锥角','data.spot_size'),.5)
                        blur=m('MAXIMUM',.006,number('混合','data.spot_blend'))
                        inner=m('MULTIPLY',half,m('SUBTRACT',1.,blur))
                        cone=p.ramp(dot,m('COSINE',half),m('COSINE',inner),'聚光灯锥')
                    else:cone=p.ramp(dot,0.,.76,'面光正面')
                    strength=m('MULTIPLY',strength,cone)
            # A black light contributes no brightness, even in the scalar bands.
            r,green,b=p.split(rgb)
            peak=m('MAXIMUM',r,m('MAXIMUM',green,b))
            strength=m('MULTIPLY',strength,peak)
            rgb=v('SCALE',rgb,m('DIVIDE',1.,m('MAXIMUM',peak,.001)))
            gain=m('DIVIDE',m('MULTIPLY',strength,2.),m('ADD',strength,1.),'高光柔压')
            for suffix,typ,field in [('方向','Vector',direction),('灯色','Vector',rgb),('强度','Float',gain)]:
                socket=g.interface.new_socket(name=title+suffix,in_out='OUTPUT',socket_type='NodeSocket'+typ)
                put(g,out.inputs[socket.name],field)
        sunlink.bind_paths(g,bound)
        return g
    except Exception:
        bpy.data.node_groups.remove(g)
        raise

def connect(g,bank):
    n=new(g,'ShaderNodeGroup',-4280,1840,'灯光绑定 · 方向 / 颜色 / 功率')
    n.node_tree=bank
    n.name='DI Studio 05'
    lights={}
    for prop,title in ROLES:
        if sunlink.binding(bank,prop):
            lights[prop]=tuple(n.outputs[title+k] for k in ('方向','灯色','强度'))
    g['_di_track_sun']=True
    g['_di_local_key']=sunlink.positional(sunlink.binding(bank))
    return lights

def bands(g,s,kind,fit,lights,primary,N,threshold):
    p=portrait.Graph(g,1400,1850)
    m,v=p.math,p.vec
    key=lights['sun_target'][2]
    direct=m('MINIMUM',1.,key)
    coverage=m('MULTIPLY',primary,direct,'主光明暗')
    contact=direct
    extra={}
    for prop,scale in [('light_fill',.72),('light_local',.54)]:
        if prop not in lights:continue
        direction,rgb,gain=lights[prop]
        d=m('SUBTRACT',v('DOT_PRODUCT',N,direction),threshold)
        field=p.ramp(d,-.32,.28,'次光源柔和分界')
        if kind=='FACE':
            field,_=portrait.face(g,s,field,fit,headframe.LIGHT+'_'+prop)
        if kind=='FACE' or kind.startswith('HAIR'):scale*=.78
        weight=m('MINIMUM',.91,m('MULTIPLY',gain,scale))
        lit=m('MULTIPLY',field,weight)
        extra[prop]=lit
        coverage=p.mix(coverage,1.,lit,'叠加受光')
        contact=m('MULTIPLY',contact,m('SUBTRACT',1.,m('MULTIPLY',lit,.68)))
    return coverage,contact,extra

def tone(g,kind,lights,col,mask,extra,N,V,facing):
    p=portrait.Graph(g,1660,-300)
    v,m=p.vec,p.math
    skin=kind=='FACE'
    hair=kind.startswith('HAIR')
    _,key_rgb,key=lights['sun_target']
    strength=.51 if skin else .67
    def tint(source,rgb,mix):
        mult=v('ADD',(1.,1.,1.),v('SCALE',v('SUBTRACT',rgb,(1.,1.,1.)),mix))
        return v('MULTIPLY',source,mult)
    result=tint(col,key_rgb,m('MULTIPLY',strength,m('MULTIPLY',mask,m('MINIMUM',key,1.))))
    # An ambient floor keeps mid-tones legible while zero-energy lights lose
    # their hue, specular, projected bangs and stepped terminator.
    exposure=m('ADD',.74,m('MULTIPLY',.24,key))
    for prop,lit in extra.items():
        direction,rgb,gain=lights[prop]
        k=(.36 if skin else .62) if prop=='light_fill' else (.38 if skin else .79)
        amount=m('MULTIPLY',lit,k)
        result=tint(result,rgb,amount)
        exposure=m('ADD',exposure,m('MULTIPLY',lit,.097 if prop=='light_fill' else .16))
        if kind in {'FOIL','HAIR','HAIR_RAW','BASE'}:
            hf=v('NORMALIZE',v('ADD',direction,V))
            shine=p.ramp(v('DOT_PRODUCT',N,hf),.82 if hair else .92,.985,'次光源反射')
            spec=m('MULTIPLY',m('MULTIPLY',gain,shine),.091 if kind=='FOIL' else .036)
            result=v('ADD',result,v('SCALE',rgb,spec))
    result=v('SCALE',result,exposure)
    if 'light_rim' in lights:
        direction,rgb,gain=lights['light_rim']
        light=p.ramp(v('DOT_PRODUCT',N,direction),-.16,.56)
        grazing=p.ramp(facing,.51 if hair else .42,.07)
        amount=m('MULTIPLY',m('MULTIPLY',light,grazing),gain,'轮廓灯遮罩')
        amount=m('MULTIPLY',amount,.067 if skin else (.205 if hair else .157))
        result=v('ADD',result,v('SCALE',rgb,amount),'轮廓灯染色')
    return result
