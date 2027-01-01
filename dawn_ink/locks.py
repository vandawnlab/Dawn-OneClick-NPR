# SPDX-License-Identifier: GPL-3.0-or-later
"""Two tapered reflection lobes along the tracked crown or user UV tangents."""
from . import headframe,portrait,tune
from .shaders import put

def base(g,s,colour):
    p=portrait.Graph(g,-3530,-4150)
    m,v=p.math,p.vec
    _,y,valid=p.split(p.attr(headframe.UV))
    lum=v('DOT_PRODUCT',colour,(.2126,.7152,.0722),'发色明度')
    # Compress only the upper range. No contrast inversion and no image edits.
    excess=m('MAXIMUM',0.,m('SUBTRACT',lum,.615))
    safe=m('DIVIDE',excess,m('MAXIMUM',.615,lum))
    amount=m('MULTIPLY',tune.val(g,s,'hair_relief'),safe)
    dim=v('SCALE',colour,m('SUBTRACT',1.,amount),'原画高亮柔压')
    tip=m('MULTIPLY',p.ramp(y,.45,-.36,'发梢位置'),valid)
    weight=m('MULTIPLY',tip,tune.val(g,s,'hair_tip'))
    n=p.node('ShaderNodeMixRGB','发梢渐变')
    n.blend_type='MULTIPLY'
    for sock,val in zip(n.inputs,(weight,dim,(*s.hair_tip_tint,1.))):put(g,sock,val)
    return n.outputs[0]

def streak(g,s,N,D,H,V,ndh,legacy):
    p=portrait.Graph(g,-3550,-820)
    v,m=p.vec,p.math
    def add(a,b):return m('ADD',a,b)
    def mul(a,b):return m('MULTIPLY',a,b)
    def sub(a,b):return m('SUBTRACT',a,b)
    def ab(a):return m('ABSOLUTE',a)
    def dot(a,b):return v('DOT_PRODUCT',a,b)
    def unit(a):return v('NORMALIZE',a)
    def param(key):return tune.val(g,s,key)
    x,y,tracked=p.split(p.attr(headframe.UV))
    raw=p.attr(headframe.FLOW)
    ok=m('GREATER_THAN',dot(raw,raw),.3)
    up=unit(p.world(v('ADD',raw,v('SCALE',(0.,0.,1.),sub(1.,ok)))))
    if s.hair_axis=='FLOW':
        # The half-aligned crown keeps the stroke continuous over neighboring locks.
        axis=unit(v('ADD',v('SCALE',D,.78),v('SCALE',N,.22)))
        guide=up
    else:
        tangent=p.node('ShaderNodeTangent','发片 UV 方向')
        tangent.direction_type='UV_MAP'
        guide=tangent.outputs[0]
        if s.hair_axis=='V':guide=v('CROSS_PRODUCT',N,guide)
        axis=N
    projected=v('SUBTRACT',guide,v('SCALE',axis,dot(guide,axis)))
    valid=p.ramp(v('LENGTH',projected),.035,.24)
    T=unit(projected)
    follow=param('hair_follow')
    # Directly drive both longitudinal and lateral travel with the world half vector.
    ht=dot(T,H)
    vt=dot(T,V)
    along=add(vt,mul(follow,sub(ht,vt)))
    lateral,_,pitch=p.split(p.attr(headframe.LIGHT))
    arc=mul(sub(x,.5),sub(x,.5))
    u=add(x,mul(.14,sub(y,.73)))
    # Asymmetric feathered cuts. These shape light only, never darken the texture.
    brush=p.node('ShaderNodeValToRGB','发束边缘 · 错落留白')
    ramp=brush.color_ramp
    ramp.interpolation='EASE'
    for e in ramp.elements:e.color=(.48,.48,.48,1.)
    for loc,val in ((.038,.25),(.086,1.),(.136,.13),(.195,.97),(.26,.76),(.274,.08),(.293,.83),
                    (.322,.98),(.362,.15),(.404,.95),(.457,.5),(.52,.99),(.556,.18),(.575,.95),
                    (.65,.82),(.66,.12),(.705,.77),(.769,.98),(.818,.15),(.882,.94),(.967,.52)):
        ramp.elements.new(loc).color=(val,val,val,1.)
    put(g,brush.inputs[0],u)
    cut=p.mix(1.,brush.outputs[0],mul(tracked,param('hair_break')))
    # Elevation changes the streak height, azimuth picks illuminated clumps.
    center=add(.54-s.hair_line*1.17,param('hair_travel'))
    half_factor=add(.50,mul(mul(lateral,follow),.34))
    select=sub(1.,p.ramp(ab(sub(x,half_factor)),.16,.61,'随灯横移'))
    select=p.mix(1.,select,tracked)
    center=add(center,mul(sub(cut,.58),.064))
    heading=add(add(.71,s.hair_line*.36),mul(mul(pitch,follow),.13))
    heading=sub(heading,add(mul(arc,.37),mul(param('hair_travel'),.56)))
    guide_height=mul(sub(y,heading),-1.54)
    d=sub(along,center)
    if s.hair_axis=='FLOW':
        d=p.mix(d,add(guide_height,mul(sub(cut,.7),.082)),mul(tracked,.74),'头顶弧面与发片切向')
    width=mul(param('hair_width'),p.mix(.14,.81,cut))
    soften=.005+.012*s.stability
    def lobe(distance,w):
        return p.ramp(ab(distance),add(w,soften),mul(w,.67),'带状反射')
    main=lobe(d,width)
    echo=mul(lobe(sub(d,.178),mul(width,.38)),param('hair_echo'))
    glint=mul(add(main,echo),mul(cut,select))
    facing=p.ramp(dot(D,H),.27,.81,'背光侧渐隐')
    # On the supplied pale hair, reserve room for a crisp second lobe.
    bright=mul(mul(glint,facing),2.61)
    if s.pen_enable:
        from . import nib
        bright=nib.reflect(g,s,p,bright,along,center,guide_height,follow,lateral,select,tracked,facing)
    return p.mix(legacy,bright,mul(valid,param('hair_aniso')),'各向异性主副光带')
