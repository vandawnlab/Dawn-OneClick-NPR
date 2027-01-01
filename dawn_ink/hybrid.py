# SPDX-License-Identifier: GPL-3.0-or-later
"""Hybrid PBR. Keep real scattering on the view ray, never pre-bake reflections."""
from .shaders import new,put

# (metalness, roughness, coat, cloth sheen, anisotropy). MMD has no standard
# physical roughness/metalness maps. The native Blender route does not use this table.
MMD={
    'FACE':(0.,.61,0.,0.,0.),'SKIN':(0.,.57,0.,0.,0.),
    'HAIR':(0.,.385,.09,.1,.52),'METAL':(1.,.235,.08,0.,.085),
    'WEAPON':(.94,.259,.15,0.,.08),'GEM':(.35,.115,.63,0.,0.),
    'ACCESSORY':(.46,.33,.23,0.,.09),'CLOTH':(0.,.725,0.,.32,0.),
    'SILK':(.04,.345,.08,.49,.31),'LACE':(0.,.645,0.,.305,0.),
    'FUR':(0.,.77,0.,.52,.24),'FEATHER':(0.,.57,.04,.33,.24),
    'LEATHER':(0.,.37,.16,.08,0.),'STOCKING':(0.,.59,0.,.28,.16),
    'WATER':(.0,.16,.52,0.,0.),'GLASS':(.0,.125,.48,0.,0.),
    'ICE':(.0,.195,.31,0.,0.),'WOOD':(.0,.62,.09,0.,.13),
    'ROCK':(.0,.86,0.,0.,0.),'PAPER':(0.,.81,0.,.05,0.)}

def amount(category,s):
    if s.medium!='HYBRID' or not s.physical or category in {
        'EXPRESSION','INK','EYE','SCLERA','SKY','EMISSION','TEETH','MOUTH','TRANSPARENT'}:
        return 0.
    if category=='FACE' and s.mmd_face:
        return min(s.face_physical,s.physical*.42)
    f={'HAIR':.70,'SKIN':.78,'METAL':1.29,'WEAPON':1.24,'GEM':1.21,
       'SILK':1.04,'LEATHER':1.06,'GLASS':1.13,'FOLIAGE':.68}.get(category,1.)
    return min(1.,s.physical*f)

def camera_mix(t,cel,physical,weight,x,y,protect=False):
    m=new(t,'ShaderNodeMixShader',x,y,'半写实 · 真实光照与分色')
    m.name='Dawn Ink · Hybrid'
    if protect:
        # In a frontal close-up physical occlusion from overlapping PMX face
        # shells and bangs can produce a second nose shadow. Keep the SDF in
        # charge across the central plane. Only the cheeks and ears mix BSDF.
        from .portrait import Graph
        from .headframe import UV
        q=Graph(t,x-1870,y-1700)
        u,v,valid=q.split(q.attr(UV))
        lateral=q.math('ABSOLUTE',q.math('SUBTRACT',u,.5))
        edge=q.ramp(lateral,.217,.405,'保护鼻翼、眼下与嘴周')
        fade=q.math('MULTIPLY',q.ramp(v,.026,.192),valid)
        amount=q.math('MULTIPLY',q.math('MULTIPLY',fade,edge),weight,'只在外侧混合物理层')
        put(t,m.inputs[0],amount)
    else:m.inputs[0].default_value=weight
    t.links.new(cel,m.inputs[1])
    t.links.new(physical,m.inputs[2])
    return m.outputs[0]

def mmd(t,base,stylized,cel,category,s,x,y):
    strength=amount(category,s)
    if not strength:return cel
    p=new(t,'ShaderNodeBsdfPrincipled',x+430,y-500,'MMD 分材质物理表面')
    p.name='Dawn Ink · MMD PBR'
    metal,rough,coat,sheen,aniso=MMD.get(category,(0.,.57,.025,.0,.0))
    def literal(key,val):
        if key in p.inputs:p.inputs[key].default_value=val
    tone=new(t,'ShaderNodeMixRGB',x+150,y-525,'保留贴图与色相')
    tone.inputs[0].default_value=.32 if category!='FACE' else .7
    put(t,tone.inputs[1],base)
    put(t,tone.inputs[2],stylized)
    put(t,p.inputs['Base Color'],tone.outputs[0])
    literal('Metallic',metal*s.mmd_metal)
    literal('Roughness',max(.06,min(.95,rough+s.mmd_rough)))
    literal('Coat Weight',coat)
    literal('Coat Roughness',max(.08,rough*.76))
    literal('Sheen Weight',sheen)
    literal('Anisotropic',aniso)
    literal('Anisotropic IOR Level',aniso)
    if category in {'SKIN','FACE'}:
        literal('Subsurface Weight',s.mmd_scatter)
        literal('Subsurface Scale',s.mmd_sss_scale)
        literal('Subsurface Radius',(1.,.452,.265))
        literal('Specular IOR Level',.205 if category=='FACE' else .315)
    if category=='FACE' and s.mmd_face:
        # The same smooth proxy that supports facial bands softens the BSDF lobe.
        from .normals import FACE
        attr=new(t,'ShaderNodeAttribute',x-325,y-1050,'脸部法线')
        attr.attribute_name=FACE
        xf=new(t,'ShaderNodeVectorTransform',x-55,y-1040,'脸部世界法线')
        xf.vector_type='NORMAL'
        xf.convert_from='OBJECT'
        xf.convert_to='WORLD'
        # A temporary disabled modifier should fall back to the native
        # surface. Feed the transform a finite vector even at zero weight.
        guard=new(t,'ShaderNodeVectorMath',x-360,y-1450,'防止空法线')
        guard.operation='DOT_PRODUCT'
        put(t,guard.inputs[0],attr.outputs['Vector'])
        put(t,guard.inputs[1],attr.outputs['Vector'])
        valid=new(t,'ShaderNodeMath',x-100,y-1450,'有效法线')
        valid.operation='GREATER_THAN'
        put(t,valid.inputs[0],guard.outputs[1])
        valid.inputs[1].default_value=1.e-7
        choose=new(t,'ShaderNodeMix',x+110,y-1440,'空法线回退')
        choose.data_type='VECTOR'
        put(t,choose.inputs[0],valid.outputs[0])
        choose.inputs[4].default_value=(0.,0.,1.)
        put(t,choose.inputs[5],attr.outputs['Vector'])
        put(t,xf.inputs[0],choose.outputs[1])
        norm=new(t,'ShaderNodeVectorMath',x+185,y-1040,'柔化高光')
        norm.operation='NORMALIZE'
        put(t,norm.inputs[0],xf.outputs[0])
        native=new(t,'ShaderNodeNewGeometry',x+320,y-1440,'原始法线')
        normal=new(t,'ShaderNodeMix',x+510,y-1440,'保留有效受光')
        normal.data_type='VECTOR'
        put(t,normal.inputs[0],valid.outputs[0])
        put(t,normal.inputs[4],native.outputs['Normal'])
        put(t,normal.inputs[5],norm.outputs[0])
        put(t,p.inputs['Normal'],normal.outputs[1])
    return camera_mix(t,cel,p.outputs[0],strength,x+750,y-325,category=='FACE' and s.mmd_face and s.center_guard)

