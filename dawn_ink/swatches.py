# SPDX-License-Identifier: GPL-3.0-or-later
"""Studio palette. Writes only to an explicitly supplied, new Principled material.

The generated coordinates follow the mesh without UVs. Portrait details and
brick courses face -Y, with +Z up. No file access or shared datablock edits.
"""
from math import pi

# Chinese style, preview sRGB, roughness, metallic, alpha, transmission
_RECIPES = {
    'FACE':('杏桃','ffdeca',.68,0,1,0),
    'SKIN':('暖蜜','f7bd9f',.62,0,1,0),
    'HAIR':('暮紫','504185',.31,0,1,0),
    'EYE':('潮汐','138b9e',.19,0,1,0),
    'SCLERA':('瓷白','fffaf4',.34,0,1,0),
    'INK':('紫墨','232039',.79,0,1,0),
    'MOUTH':('樱桃','a03e59',.45,0,1,0),
    'TEETH':('象牙','fff4db',.4,0,1,0),
    'EXPRESSION':('蔷薇红晕','ff8193',.78,0,.49,0),
    'CLOTH':('靛青细织','365a91',.84,0,1,0),
    'SILK':('赤霞','dc4364',.24,0,1,0),
    'FUR':('软栗','edbc87',.88,0,1,0),
    'LEATHER':('焦糖','994d38',.48,0,1,0),
    'LACE':('蓝雪纱','dceaff',.7,0,.74,0),
    'STOCKING':('烟紫','4f3b62',.47,0,.79,0),
    'FEATHER':('孔雀青','30adb3',.45,0,1,0),
    'ACCESSORY':('珊瑚釉','fb7060',.22,.12,1,0),
    'METAL':('鎏金','edb24e',.22,.95,1,0),
    'WEAPON':('青钢','8fa9cb',.21,.89,1,0),
    'PAPER':('米白棉纸','f6deaa',.84,0,1,0),
    'PROP':('航海蓝','286c82',.48,.18,1,0),
    'GLASS':('浅海蓝','91deeb',.075,0,.73,.85),
    'GEM':('紫晶','9c51ed',.14,.13,1,.28),
    'EMISSION':('萤火','ffc049',.33,0,1,0),
    'TRANSPARENT':('翡翠薄膜','65e1c1',.15,0,.31,0),
    'PLASTIC':('柑橘','ff842c',.28,0,1,0),
    'BUILDING':('赤陶砖','c76450',.81,0,1,0),
    'LAND':('赭砂','cc945b',.84,0,1,0),
    'ROCK':('蓝灰岩','8692aa',.91,0,1,0),
    'WOOD':('榉木','c7884e',.6,0,1,0),
    'GRASS':('青禾','8eca50',.8,0,1,0),
    'FOLIAGE':('林荫','36926a',.73,0,1,0),
    'FLOWER':('木槿','fc80a8',.5,0,1,0),
    'WATER':('浅滩','1cbacb',.15,.05,1,0),
    'ICE':('冰川','7ed6f0',.15,.03,.96,.14),
    'SNOW':('初雪','f0f9ff',.62,0,1,0),
    'CLOUD':('积云','eff6ff',.99,0,1,0),
    'FOG':('海雾','d3e4fc',1,0,.36,0),
    'SKY':('黄昏星幕','6066c3',.95,0,1,0),
    'GENERAL':('薄荷','7acebe',.6,0,1,0),
}
NAMES={k:r[0] for k,r in _RECIPES.items()}
COLORS={k:r[1] for k,r in _RECIPES.items()}

def rgb(h):
    def lin(t):
        x=int(t,16)/255
        return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4
    return (lin(h[:2]),lin(h[2:4]),lin(h[4:6]),1.)

def populate(mat,key):
    name,hexcode,rough,metal,alpha,trans=_RECIPES[key]
    t=mat.node_tree
    out=t.get_output_node('ALL')
    if not out or not out.inputs['Surface'].is_linked:
        raise ValueError('请提供新建的原理化材质')
    bs=out.inputs['Surface'].links[0].from_node
    if bs.type!='BSDF_PRINCIPLED' or any(i.is_linked for i in bs.inputs):
        raise ValueError('只接受未接入其他节点的原理化材质')
    mat.diffuse_color=(*rgb(hexcode)[:3],alpha)
    mat.roughness=rough
    mat.metallic=metal
    for sock,val in (('Base Color',rgb(hexcode)),('Roughness',rough),('Metallic',metal),
                     ('Alpha',alpha),('Transmission Weight',trans)):
        bs.inputs[sock].default_value=val
    if key in {'GLASS','GEM','ICE'}:
        bs.inputs['IOR'].default_value={'GLASS':1.46,'GEM':1.64,'ICE':1.31}[key]
    if key in {'PLASTIC','ACCESSORY','GEM','LEATHER'}:
        bs.inputs['Coat Weight'].default_value=.17 if key=='LEATHER' else .35
    if key in {'FUR','SILK','CLOTH','LACE'}:
        bs.inputs['Sheen Weight'].default_value=.18
    if key=='EMISSION':
        bs.inputs['Emission Color'].default_value=rgb('ff9528')
        bs.inputs['Emission Strength'].default_value=2.3

    # Small, native graphs. Place each input to the left of its consumers.
    made=[]
    def node(kind,label):
        n=t.nodes.new('ShaderNode'+kind)
        n.label=label
        made.append(n)
        return n
    def put(sock,val):
        if hasattr(val,'node'):
            t.links.new(val,sock)
        elif isinstance(val,str):
            sock.default_value=rgb(val)
        else:
            sock.default_value=val
    def op(kind,a,b=0.,title=''):
        n=node('Math',title)
        n.operation=kind
        put(n.inputs[0],a)
        put(n.inputs[1],b)
        return n.outputs[0]
    def co():
        nonlocal tex
        if tex is None:
            tex=node('TexCoord','网格坐标')
        return tex.outputs['Generated']
    def axes():
        nonlocal xyz
        if xyz is None:
            xyz=node('SeparateXYZ','局部轴')
            put(xyz.inputs[0],co())
        return xyz.outputs
    def scaled(x,y,z):
        n=node('VectorMath','纹路比例')
        n.operation='MULTIPLY'
        put(n.inputs[0],co())
        put(n.inputs[1],(x,y,z))
        return n.outputs[0]
    def distance(x,z):
        n=node('VectorMath','虹膜投影')
        n.operation='DISTANCE'
        put(n.inputs[0],scaled(1,0,1))
        put(n.inputs[1],(x,0,z))
        return n.outputs['Value']
    def ramp(f,stops,label,interp='LINEAR'):
        n=node('ValToRGB',label)
        n.width=216
        put(n.inputs[0],f)
        r=n.color_ramp
        r.interpolation=interp
        for i,(position,c) in enumerate(stops):
            el=r.elements[i] if i<2 else r.elements.new(position)
            el.position=position
            el.color=rgb(c)
        return n.outputs[0]
    def mix(f,a,b):
        n=node('MixRGB','叠色')
        for i,s in enumerate((f,a,b)):
            put(n.inputs[i],s)
        return n.outputs[0]
    def noise(scale,detail=2.,stretch=None):
        n=node('TexNoise','柔和纹理')
        put(n.inputs['Vector'],scaled(*stretch) if stretch else co())
        n.inputs['Scale'].default_value=scale
        n.inputs['Detail'].default_value=detail
        n.inputs['Roughness'].default_value=.52
        return n.outputs['Fac']
    def cell(scale,edge=False,stretch=None):
        n=node('TexVoronoi','晶格' if edge else '分布')
        n.feature='DISTANCE_TO_EDGE' if edge else 'F1'
        put(n.inputs['Vector'],scaled(*stretch) if stretch else co())
        n.inputs['Scale'].default_value=scale
        return n.outputs['Distance']
    def wave(freq,axis,distort):
        n=node('TexWave','纹路')
        n.wave_type='BANDS'
        n.bands_direction=axis
        put(n.inputs['Vector'],co())
        n.inputs['Scale'].default_value=freq
        n.inputs['Distortion'].default_value=distort
        n.inputs['Detail'].default_value=2.
        n.inputs['Detail Scale'].default_value=1.6
        return n.outputs['Fac']
    def gray(f,low,high,inv=False):
        n=node('MapRange','渐变范围')
        n.interpolation_type='SMOOTHSTEP'
        for i,v in enumerate((f,low,high,float(inv),float(not inv))):
            put(n.inputs[i],v)
        return n.outputs[0]
    tex=xyz=None
    color=opacity=None
    if key=='EYE':
        d=distance(.5,.5)
        iris=ramp(d,[(0,'181732'),(.156,'181732'),(.17,'16718a'),(.27,'43e4d7'),(.345,'155a8b'),(.371,'171933'),(.41,'171933'),(.422,'fffaf6')],'瞳孔 · 虹膜 · 眼白')
        shade=op('MULTIPLY',gray(axes()['Z'],.41,.77),gray(d,.35,.405,True))
        color=mix(op('MULTIPLY',shade,.83),iris,'221e4a')
        for x,z,r in ((.354,.69,.07),(.706,.394,.034),(.442,.777,.021)):
            color=mix(gray(distance(x,z),r-.005,r+.003,True),color,'ffffff')
    elif key=='EXPRESSION':
        opacity=op('MULTIPLY',gray(distance(.5,.5),.05,.49,True),alpha)
    elif key=='HAIR':
        color=ramp(axes()['Z'],[(0,'a37abe'),(.42,'5c478e'),(1,'312750')],'发梢渐变','EASE')
    elif key in {'METAL','WEAPON'}:
        data=node('TexCoord','环境反射')
        split=node('SeparateXYZ','反射方向')
        put(split.inputs[0],data.outputs['Reflection'])
        f=op('MULTIPLY_ADD',split.outputs['Z'],.5)
        f.node.inputs[2].default_value=.5
        colors=('894128','eb9e3f','ffe291','a05d28','da8433','fff3b0','ffcf65') if key=='METAL' else ('374966','6988ad','ccf2ff','4c668e','7591a9','ebfcff','8ab2d6')
        color=ramp(f,list(zip((0,.31,.43,.468,.57,.72,1),colors)),'冷暖反射带')
    elif key=='SILK':
        color=ramp(wave(1.24,'DIAGONAL',1.55),[(0,'922140'),(.57,'d32e58'),(.91,'f76c81'),(1,'ffafaa')],'丝缎柔光','EASE')
    elif key=='LACE':
        f=cell(13.,True)
        opacity=op('ADD',.11,op('MULTIPLY',gray(f,.024,.082,True),.86))
        color=ramp(f,[(.01,'ffffff'),(.14,'a6c0f9')],'薄纱网纹')
    elif key=='FEATHER':
        color=ramp(axes()['Z'],[(0,'172f6e'),(.42,'1487a2'),(.77,'59e7c8'),(1,'fff5b7')],'羽端渐变')
    elif key in {'LEATHER','CLOTH','PAPER','FUR','GRASS'}:
        a,b,n,ratio={'LEATHER':('783925','bc714c',32,None),'CLOTH':('2a4878','4d73a8',42,(1,1,2.5)),
            'PAPER':('e2bf8d','fff3c3',31,None),'FUR':('c27549','ffdeb0',11,(4,4,.78)),
            'GRASS':('3a9a59','cfec60',6,(3.7,3.7,.85))}[key]
        color=ramp(noise(n,1.,ratio),[(.25,a),(.76,b)],'细纹')
    elif key=='WOOD':
        f=wave(4.4,'X',8.3)
        color=ramp(f,[(0,'90532f'),(.105,'ad6637'),(.23,'e4a45b'),(.62,'da9452'),(.99,'bd7745')],'木纹')
    elif key=='BUILDING':
        v=node('VectorRotate','立面方向')
        v.rotation_type='X_AXIS'
        put(v.inputs['Vector'],co())
        v.inputs['Angle'].default_value=-pi/2
        n=node('TexBrick','赤陶砖墙')
        put(n.inputs['Vector'],v.outputs[0])
        for k,value in [('Color1','df8561'),('Color2','b14c44'),('Mortar','ffd8af'),('Scale',3.1),('Mortar Size',.015),('Mortar Smooth',.05),('Brick Width',.59),('Row Height',.297)]:
            put(n.inputs[k],value)
        n.offset=.5
        n.offset_frequency=2
        color=n.outputs['Color']
    elif key in {'LAND','FOLIAGE','ROCK','FLOWER','SNOW','CLOUD'}:
        a,b,c,k={'LAND':('a86b43','d59e64','efc784',5),'FOLIAGE':('197364','369866','88c65a',5.4),
            'ROCK':('596886','8190aa','b3c6d7',3.2),'FLOWER':('dc4087','fa7298','ffd0c7',3.6),
            'SNOW':('bcd4f2','e1effa','fffffc',7.),'CLOUD':('b1caf1','eaf7ff','fffef6',3.3)}[key]
        f=noise(k,1.75)
        if key=='ROCK':
            f=mix(.34,f,cell(4.))
        if key in {'FOLIAGE','ROCK','LAND'}:
            stops=[(0,a),(.426,a),(.452,b),(.56,b),(.59,c)]
        else:
            stops=[(.24,a),(.52,b),(.79,c)]
        color=ramp(f,stops,'色斑','EASE')
    elif key=='SKY':
        z=axes()['Z']
        dusk=ramp(z,[(0,'ffba83'),(.24,'f98592'),(.52,'8464b4'),(.8,'39468f'),(1,'182653')],'黄昏天际')
        stars=op('MULTIPLY',gray(cell(17),.025,.106,True),gray(z,.28,.61))
        color=mix(stars,dusk,'fffbe7')
    elif key=='FOG':
        z=axes()['Z']
        color=ramp(z,[(0,'a8c4e0'),(1,'fff3d9')],'雾色')
        opacity=op('MULTIPLY',gray(z,.03,.96,True),gray(noise(4.,1,(1,1,3)),.14,.93))
    elif key=='WATER':
        f=noise(2.7,1.9,(1.25,6.,5.))
        color=ramp(f,[(.26,'0c7db5'),(.49,'14bacc'),(.63,'4ce6d8'),(.676,'b5fff6'),(.69,'fffef2')],'波纹与白沫')
    elif key=='ICE':
        color=ramp(cell(3.8,True),[(0,'ffffff'),(.018,'cdf6ff'),(.04,'71cce9'),(.35,'3788ce')],'冰裂纹')
    elif key=='GEM':
        f=cell(2.7)
        color=ramp(f,[(0,'522483'),(.31,'7941ce'),(.44,'a666e6'),(.57,'ddadff'),(.76,'ad7aff')],'紫晶色带','CONSTANT')
    elif key in {'GLASS','STOCKING','TRANSPARENT'}:
        n=node('LayerWeight','掠射角')
        opacity=mix(n.outputs['Facing'],(alpha,)*3+(1.,),(min(1.,alpha+.22),)*3+(1.,))
        if key=='GLASS':
            color=ramp(axes()['Z'],[(0,'39a9c9'),(1,'d0ffff')],'渐变玻璃')
    if color is not None:
        put(bs.inputs['Base Color'],color)
    if opacity is not None:
        put(bs.inputs['Alpha'],opacity)
    # Lay out generated nodes by the longest path to the Principled shader.
    nodes=set(made)
    depth={}
    def visit(n,d):
        if depth.get(n,-1)>=d:
            return
        depth[n]=d
        for s in n.inputs:
            for l in s.links:
                if l.from_node in nodes:
                    visit(l.from_node,d+1)
    visit(bs,0)
    rows={}
    for n in reversed(made):
        d=depth[n]
        x,y=bs.location
        n.location=(x-286*d,y-rows.get(d,0)*530)
        n.select=False
        rows[d]=rows.get(d,0)+1
    bs.label=name
    return mat