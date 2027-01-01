# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional screentones for environments. No frame history or textures."""
import bpy
from math import tau

def finish(g,s,col,lit,kind):
    """lit is the diffuse band weight, 0 in shadow and 1 in direct light."""
    if s.medium!='COMIC' or kind in {'FLAT','SKIP'}:
        return col
    isface=kind=='FACE'
    def add(typ,x,y,label):
        n=g.nodes.new('ShaderNode'+typ)
        n.location=1560+x,y
        n.label=label
        return n
    def put(socket,v):
        if isinstance(v,bpy.types.NodeSocket):
            g.links.new(v,socket)
        else:
            socket.default_value=v
    def math(op,x,y,a,b=0,label=''):
        n=add('Math',x,y,label)
        n.operation=op
        put(n.inputs[0],a)
        put(n.inputs[1],b)
        return n.outputs[0]
    def vec(op,x,y,a,b,label=''):
        n=add('VectorMath',x,y,label)
        n.operation=op
        put(n.inputs[0],a)
        put(n.inputs[1],b)
        return n.outputs[1 if op=='DOT_PRODUCT' else 0]
    def ramp(x,y,v,lo,hi,out0,out1,label,soft=True):
        n=add('MapRange',x,y,label)
        n.interpolation_type='SMOOTHSTEP' if soft else 'LINEAR'
        n.clamp=True
        for slot,value in zip(n.inputs,(v,lo,hi,out0,out1)):
            put(slot,value)
        return n.outputs[0]
    def mix(x,y,fac,a,b,label,op='MIX'):
        n=add('MixRGB',x,y,label)
        n.blend_type=op
        for sock,value in zip(n.inputs,(fac,a,b)):
            put(sock,value)
        return n.outputs[0]
    # Character surfaces never enter a print screen / noise branch. This also
    # protects accessories sharing an MMD mesh. Only environment profiles opt in.
    if kind!='ENV_ART' or not s.env_print:
        sat=add('HueSaturation',420,1100,'干净美漫分色')
        # Opaque graphic shadow shapes, with a gentler split on the face.
        # No character UV ever receives paper, noise or halftone dots.
        sat.inputs['Saturation'].default_value=1.075 if isface else 1.17
        put(sat.inputs['Color'],col)
        band=ramp(420,635,lit,.355,.62,0.,1.,'漫画明暗分区')
        shadow=(.875,.56,.73,1) if isface else (.485,.397,.79,1)
        bright=(1.057,1.021,.94,1) if isface else (1.136,1.045,.884,1)
        tone=mix(740,940,band,shadow,bright,'冷暗与暖亮')
        graphic=mix(986,940,.45 if isface else .91,sat.outputs[0],tone,'人物无网纹','MULTIPLY')
        return mix(1230,940,.017 if isface else .041,graphic,(.076,.027,.235,1),'深紫墨色')
    coord=add('TexCoord',0,-20,'跟随网格的未变形坐标').outputs['Generated']
    # Object-space oblique print screen. The small depth component prevents the
    # phase degenerating on side planes. A round spot forms at each lattice cell.
    freq=max(4.,s.dot_scale)
    def phase(axis,y,label):
        return vec('DOT_PRODUCT',215,y,coord,tuple(q*freq*tau for q in axis),label)
    x=phase((.91,.225,.415),-10,'网版经向')
    y=phase((-.415,-.34,.91),-345,'网版纬向')
    a=math('COSINE',430,-10,x)
    b=math('COSINE',430,-345,y)
    dot=math('ADD',647,-20,a,b,'圆形网点')
    th=ramp(436,450,lit,0.,1.,.19 if not isface else .62,1.92 if isface else 1.56,'亮区收点',False)
    delta=math('SUBTRACT',850,245,dot,th)
    alpha=ramp(1070,231,delta,-.25,.25,0.,.66 if isface else .86,'圆点印墨')
    if s.hatching:
        def hatch(z,v,ratio,lo,hi,opacity):
            f=math('MULTIPLY',655,z,v,ratio)
            w=math('COSINE',866,z,f)
            line=ramp(1075,z,w,.745,.962,0.,opacity,'斜排线')
            weight=ramp(1075,z-278,lit,lo,hi,1.,0.,'暗面叠印')
            return math('MULTIPLY',1293,z,line,weight)
        primary=hatch(-470,y,.80,.08,.73,.78)
        secondary=hatch(-1060,x,.72,.00,.33,.70)
        cross=math('MAXIMUM',1490,-555,primary,secondary,'交叉排线')
        alpha=math('MAXIMUM',1705,88,alpha,cross,'合并线网')
    hsv=add('HueSaturation',655,918,'高饱和套色')
    hsv.inputs['Saturation'].default_value=1.08 if isface else 1.21
    put(hsv.inputs['Color'],col)
    paper=hsv.outputs[0]
    tone=mix(1305,928,lit,(.66,.57,.85,1),(1.12,1.018,.94,1),'冷暗暖亮')
    paper=mix(1520,928,.42 if isface else .82,paper,tone,'印刷反差','MULTIPLY')
    ink=(.38,.094,.115,1) if isface else (.014,.010,.043,1)
    amount=math('MULTIPLY',1930,80,alpha,min(1.25,s.paper_strength/.78),'网点强度')
    return mix(2140,928,amount,paper,ink,'双色网点')
