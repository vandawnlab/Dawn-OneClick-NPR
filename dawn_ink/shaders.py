# SPDX-License-Identifier: GPL-3.0-or-later
"""One native shader group per operation. No Python needed at render time."""
import bpy
from .profiles import LOOKS, ENV

def new(tree, node_type, x, y, label=''):
    n = tree.nodes.new(node_type)
    n.location = (x,y)
    n.label = label
    return n

def put(tree, socket, value):
    if isinstance(value,bpy.types.NodeSocket):
        tree.links.new(value,socket)
    else:
        socket.default_value = value

def family(category,s):
    if category in {'EYE','SCLERA'} and (s.eye_depth or s.eye_glint or s.iris_rim or s.iris_gradient):
        return category
    if s.foil_zones and category in {'METAL','WEAPON','ACCESSORY','GEM'}:return 'FOIL'
    if category in {'METAL','WEAPON','ACCESSORY'} and s.metal_steps:
        return 'FOIL'
    if category in {'INK','EXPRESSION','TEETH','MOUTH','EMISSION','TRANSPARENT','GLASS','SKY','EYE','SCLERA'}:
        return 'FLAT'
    if category=='FACE' and s.mmd_face:
        return 'FACE'
    if category=='HAIR':
        return 'HAIR'
    if category in {'SKIN','CLOTH','SILK','FUR','STOCKING','LACE','FEATHER','LEATHER'}:
        return 'SOFT'
    return 'BASE'

def build(s,kind='BASE',fit=None,bank=None,metal=None,release=None):
    tree = bpy.data.node_groups.new('Dawn Ink  /  '+kind+' · '+s.bands+' tones · '+s.lighting,'ShaderNodeTree')
    try:
        _graph(tree,s,kind,fit,bank,metal,release)
    except Exception:
        bpy.data.node_groups.remove(tree)
        raise
    return tree

def _graph(g,s,kind,fit=None,bank=None,metal=None,release=None):
    from . import portrait,tune
    tune.create(g,s,kind,fit,bool(release))
    lights=None
    # Eye/line layers keep their painted colours and independent eye glints.
    # Share the key's energy gate so a disabled lamp cannot shade them.
    protected=kind in {'FLAT','EYE','SCLERA'}
    if bank:
        from . import studio
        lights=studio.connect(g,bank)
    L=lights['sun_target'][0] if lights else portrait.sun(g,s)
    def interface(name,typ,output=False):
        return g.interface.new_socket(name=name,in_out='OUTPUT' if output else 'INPUT',
                                      socket_type='NodeSocket'+typ)
    interface('底色','Color')
    interface('暗部乘色','Color')
    for label in ['亮面','分界','边缘光','高光','内描线','雾量']:
        interface(label,'Float')
    for label,default,lo,hi in (('阴影深度',1.,0.,1.65),('高光宽幅',1.,.25,2.5),('内线浓度',1.,0.,1.),('局部脸影',0.,-.35,.35)):
        sock=interface(label,'Float');sock.min_value=lo;sock.max_value=hi;sock.default_value=default
    for label in ('高光色','墨线颜色'):interface(label,'Color')
    g['_di_slot_11']=kind
    limits={'亮面':(.05,2.),'分界':(-1,1),'边缘光':(0.,2.5),'高光':(0.,2.5),'内描线':(0.,.52),'雾量':(0.,1.)}
    for item in g.interface.items_tree:
        if item.name in limits:item.min_value,item.max_value=limits[item.name]
    interface('色彩','Color',True)
    if release:interface('分离后发色','Color',True)
    if metal:
        from . import alloy
        controls=alloy.connect(g,metal)
    def inp(x,y):
        return new(g,'NodeGroupInput',x,y).outputs
    def vec(op,x,y,a,b=None,label=''):
        n = new(g,'ShaderNodeVectorMath',x,y,label)
        n.operation = op
        put(g,n.inputs[0],a)
        if b is not None:
            put(g,n.inputs['Scale'] if op=='SCALE' else n.inputs[1],b)
        return n.outputs[1 if op=='DOT_PRODUCT' else 0]
    def mathnode(op,x,y,a,b,label=''):
        n = new(g,'ShaderNodeMath',x,y,label)
        n.operation = op
        put(g,n.inputs[0],a)
        put(g,n.inputs[1],b)
        return n.outputs[0]
    def ramp(x,y,v,lo,hi,label):
        n = new(g,'ShaderNodeMapRange',x,y,label)
        n.interpolation_type = 'SMOOTHSTEP'
        n.clamp = True
        put(g,n.inputs[0],v)
        put(g,n.inputs[1],lo)
        put(g,n.inputs[2],hi)
        return n.outputs[0]
    def mix(x,y,fac,a,b,label,op='MIX'):
        n = new(g,'ShaderNodeMixRGB',x,y,label)
        n.blend_type = op
        for sock,val in zip(n.inputs,(fac,a,b)):
            put(g,sock,val)
        return n.outputs[0]
    # Use world-space geometry, keeping original bump noise out of band boundaries.
    geo = new(g,'ShaderNodeNewGeometry',-2440,370,'表面与观察方向')
    N,V = geo.outputs['Normal'],geo.outputs['Incoming']
    if kind in {'FACE','HAIR','SOFT'}:
        # Interpolated vectors computed only on the evaluated mesh. The fallback
        # keeps an ordinary surface functional even after the modifier is disabled.
        from .normals import FACE,SOFT
        attr=new(g,'ShaderNodeAttribute',-2900,1010,'动态受光法线')
        attr.attribute_name=FACE if kind=='FACE' else SOFT
        xf=new(g,'ShaderNodeVectorTransform',-2670,1010,'物体 → 世界')
        xf.vector_type='NORMAL'
        xf.convert_from='OBJECT'
        xf.convert_to='WORLD'
        fac=1. if kind=='FACE' else s.smoothing
        def vblend(x,y,weight,a,b,title):
            node=new(g,'ShaderNodeMix',x,y,title)
            node.data_type='VECTOR'
            node.factor_mode='UNIFORM'
            put(g,node.inputs[0],weight)
            put(g,node.inputs[4],a)
            put(g,node.inputs[5],b)
            return node.outputs[1]
        # Normal transforms may produce NaN for zero-length inputs. A zero
        # blend weight cannot remove NaN later. Guard before transforming.
        length2=vec('DOT_PRODUCT',-3530,650,attr.outputs['Vector'],attr.outputs['Vector'])
        present=mathnode('GREATER_THAN',-3300,650,length2,.00001)
        safe=vblend(-3070,650,present,(0.,0.,1.),attr.outputs['Vector'],'跳过空法线')
        put(g,xf.inputs[0],safe)
        blend=vblend(-2440,945,fac,N,xf.outputs[0],'法线权重')
        norm=vec('NORMALIZE',-2230,945,blend)
        N=vec('NORMALIZE',-1780,680,vblend(-1980,725,present,N,norm,'无属性时用原法线'))
    diffuse_normal=N
    if kind=='HAIR':
        from .headframe import HAIR
        crown=new(g,'ShaderNodeAttribute',-3140,2160,'头部体积受光')
        crown.attribute_name=HAIR
        local=crown.outputs['Vector']
        tr=new(g,'ShaderNodeVectorTransform',-2910,2130,'头部受光方向 → 世界')
        tr.vector_type='NORMAL'
        tr.convert_from='OBJECT'
        tr.convert_to='WORLD'
        squared=vec('DOT_PRODUCT',-3630,2500,local,local)
        has_axis=mathnode('GREATER_THAN',-3370,2500,squared,1.e-8)
        safe_axis=vblend(-3130,2540,has_axis,(0.,0.,1.),local,'发梢零向量保护')
        put(g,tr.inputs[0],safe_axis)
        power=mathnode('MULTIPLY',-2470,2280,squared,tune.val(g,s,'hair_form'))
        mixed=vblend(-2220,2040,power,N,vec('NORMALIZE',-2510,2040,tr.outputs[0]),'头发大块影 · 保留发束')
        diffuse_normal=vec('NORMALIZE',-1970,1980,mixed)
    if s.lighting == 'SCENE' and kind!='FACE':
        diff = new(g,'ShaderNodeBsdfDiffuse',-1740,940,'白模受光')
        diff.inputs[0].default_value = (1,1,1,1)
        put(g,diff.inputs['Normal'],diffuse_normal)
        conv = new(g,'ShaderNodeShaderToRGB',-1520,940,'EEVEE 明暗')
        g.links.new(diff.outputs[0],conv.inputs[0])
        bw = new(g,'ShaderNodeRGBToBW',-1310,940)
        g.links.new(conv.outputs[0],bw.inputs[0])
        light = mathnode('MULTIPLY',-1100,940,bw.outputs[0],s.gain,'灯光增益')
    else:
        light = vec('DOT_PRODUCT',-1100,940,diffuse_normal,L,'N · L 方向光')
    params = inp(-1100,560)
    d = mathnode('SUBTRACT',-900,940,light,params['分界'],'相对明度')
    width = max(.0001,s.softness*.5,s.stability*.062)
    if kind=='FACE':
        width=max(.012,s.face_softness*.5)
    if kind.startswith('HAIR'):
        width=max(.046,width)
    if kind=='SOFT':
        width=max(.033,width)
    if s.bands == '3' and kind!='FACE':
        a = ramp(-680,1020,d,-.215-width,-.215+width,'暗 → 中')
        b = ramp(-680,700,d,.215-width,.215+width,'中 → 亮')
        value = mathnode('MULTIPLY',-245,980,
                mathnode('ADD',-450,955,a,b),.5,'三阶明度')
    else:
        value = ramp(-540,940,d,-width,width,'暗 → 亮')
    if kind=='FACE':
        value,face_y=portrait.face(g,s,value,fit)
    contact=direct=None
    if lights:
        direct=mathnode('MINIMUM',80,1880,1.,lights['sun_target'][2],'主光覆盖')
        if protected:
            value=mathnode('MULTIPLY',80,1650,value,direct,'主光影响 · 保留眼神光')
        else:
            key_mask=value
            value,contact,extra=studio.bands(g,s,kind,fit,lights,value,diffuse_normal,params['分界'])
    src = inp(-420,470)
    delta=vec('SUBTRACT',-422,154,src['暗部乘色'],(1.,1.,1.))
    shaded=vec('MAXIMUM',-110,330,vec('ADD',-312,290,(1.,1.,1.),vec('SCALE',-514,350,delta,src['阴影深度'])),(0.,0.,0.),'局部暗部用色')
    lit = mix(-20,940,value,shaded,src['亮面'],'色阶')
    base_colour=src['底色']
    trace=None
    if release:
        from . import reflow
        trace=reflow.shader(g,s,base_colour,release)
        base_colour=trace[0]
    if kind.startswith('HAIR') and s.hair_v2:
        from . import locks
        base_colour=locks.base(g,s,base_colour)
    col = mix(210,940,1.0,base_colour,lit,'保留原始底色','MULTIPLY')
    if kind=='FACE' and fit:
        col=portrait.nose(g,s,col,value,fit,direct)
    if kind=='FACE' and s.bangs:
        col=portrait.bangs(g,s,col,face_y,value,contact)
    face = mathnode('ABSOLUTE',-855,115,vec('DOT_PRODUCT',-1110,90,N,V,'朝向'),0,'保护反向法线')
    spec_half = vec('NORMALIZE',-850,-240,
        vec('ADD',-1090,-240,V,L,'观察 + 高光方向'))
    ndh = vec('DOT_PRODUCT',-620,-240,N,spec_half,'N · H')
    if kind.startswith('HAIR'):
        # A broad stylized lobe, shaped by a narrow band across the crown.
        axis=vec('DOT_PRODUCT',-1110,-540,N,(0.,0.,1.),'发束朝上程度')
        band=mathnode('ABSOLUTE',-675,-540,
            mathnode('SUBTRACT',-880,-540,axis,s.hair_line),0)
        streak=ramp(-435,-555,band,s.hair_width+.055,s.hair_width*.42,'光带宽度')
        glint=mathnode('MULTIPLY',-190,-390,streak,
            ramp(-405,-240,ndh,.55,.95,'迎光区域'),'发束亮带')
        if s.hair_v2:glint=locks.streak(g,s,N,diffuse_normal,spec_half,V,ndh,glint)
        else:glint=portrait.anisotropy(g,s,N,spec_half,ndh,glint)
        glint=portrait.paint(g,s,glint)
        glint=mathnode('MULTIPLY',-15,-730,glint,tune.val(g,s,'hair_sheen'),'亮带强度')
    else:
        wide=mathnode('SUBTRACT',-700,-650,params['高光宽幅'],1.,'高光宽度偏移')
        glint = ramp(-405,-240,mathnode('ADD',-498,-540,ndh,mathnode('MULTIPLY',-527,-770,wide,.055)),.948,.974,'块面高光')
    k = inp(0,340)
    if kind.startswith('HAIR'):
        expo=mathnode('DIVIDE',0,-937,1.,k['高光宽幅'])
        glint=mathnode('POWER',225,-758,mathnode('MAXIMUM',0,-1110,glint,0.),expo,'局部高光宽度')
    spec = mathnode('MULTIPLY',225,305,glint,k['高光'],'亮斑')
    if lights:
        spec=mathnode('MULTIPLY',230,-225,spec,direct if protected else lights['sun_target'][2],'主光功率')
    highlight=k['高光色']
    if kind.startswith('HAIR') and s.hair_v2 and s.pen_enable:
        # Preserve the local hue on fair hair, leaving white for micro accents.
        p=portrait.Graph(g,150,-3460)
        lum=p.vec('DOT_PRODUCT',col,(.2126,.7152,.0722))
        limiter=p.math('MAXIMUM',.29,p.math('SUBTRACT',1.091,p.math('MULTIPLY',.746,lum)))
        spec=p.math('MULTIPLY',spec,p.mix(1.,limiter,tune.val(g,s,'pen_mix')),'高光留色')
    if trace:
        mark=trace[1]
        if lights:mark=mathnode('MULTIPLY',80,-817,mark,direct,'主光功率 · 原纹')
        soften=mathnode('MULTIPLY',80,-987,trace[2],.605,'保留原笔触')
        spec=mathnode('ADD',340,-970,mark,mathnode('MULTIPLY',120,-1080,spec,mathnode('SUBTRACT',80,-1220,1.,soften)),'原纹与手绘混合')
    col = mix(430,940,spec,col,highlight,'高光','ADD')
    if kind in {'EYE','SCLERA','FOIL'} and not metal:
        col=portrait.detail(g,s,col,kind,face,ndh,direct)
    if not lights and kind not in {'EYE','SCLERA','FLAT'} and (s.bounce or s.fill_power):
        col=portrait.grading(g,s,col,value,kind,N,L)
    rim = ramp(-515,90,face,s.rim_span+.067,s.rim_span*.56,'掠射区')
    if s.rim_wrap:
        keyside=vec('DOT_PRODUCT',-370,-305,N,L,'受光侧')
        back=vec('DOT_PRODUCT',-365,-465,L,V,'背光')
        gate=ramp(-135,-460,mathnode('SUBTRACT',-365,-662,keyside,mathnode('MULTIPLY',-555,-673,back,.47)),-.23,.60,'主光侧轮廓')
        amount=mathnode('ADD',55,-465,1.-s.rim_wrap,mathnode('MULTIPLY',-141,-702,gate,s.rim_wrap))
        rim=mathnode('MULTIPLY',265,-390,rim,amount,'背光增强')
    outer = mathnode('MULTIPLY',460,230,rim,k['边缘光'],'轮廓提亮')
    if lights:
        outer=mathnode('MULTIPLY',560,-195,outer,direct if protected else lights['sun_target'][2])
    col = mix(660,940,outer,col,(*s.rim_tint,1.),'有色轮廓光','ADD')
    if lights and not protected:
        col=studio.tone(g,kind,lights,col,key_mask,extra,diffuse_normal,V,face)
    if metal:
        col=alloy.apply(g,col,base_colour,N,V,L,ndh,face,lights,controls)
    # A thin facing mask. Its width is an angle, never a promise of pixel width.
    edge = mathnode('SUBTRACT',675,215,k['内描线'],face,'视角阈值')
    mask = ramp(895,205,edge,0.0,.055,'内缘墨线')
    if kind.startswith('HAIR'):
        # Tangent-facing normals on overlapping ribbons can draw an isolated
        # hook in the crown. Keep authored texture strokes and Z silhouettes.
        mask=mathnode('MULTIPLY',1100,205,mask,tune.val(g,s,'hair_ink'),'发片内描线')
    mask=mathnode('MULTIPLY',1290,200,mask,k['内线浓度'],'局部线条浓度')
    col = mix(1100,940,mask,col,k['墨线颜色'],'墨色')
    if s.fog > 0:
        cam = new(g,'ShaderNodeCameraData',660,-190,'相机空间')
        dist = ramp(900,-190,cam.outputs['View Z Depth'],s.near,s.far,'空气透视')
        fog = mathnode('MULTIPLY',1120,190,dist,k['雾量'])
        col = mix(1330,940,fog,col,(*s.fog_color,1),'远景雾色')
    if s.medium=='COMIC' and kind not in {'FLAT','EYE','SCLERA'}:
        from . import illustration
        col=illustration.finish(g,s,col,value,kind)
    if s.medium=='HYBRID' and kind not in {'FLAT','EYE','SCLERA'}:
        sat=new(g,'ShaderNodeHueSaturation',1590,900,'半写实 · 色彩饱和度')
        sat.inputs['Saturation'].default_value=1.+(s.saturation-1.)*(.45 if kind=='FACE' else 1.)
        put(g,sat.inputs['Color'],col)
        col=sat.outputs[0]
    out = new(g,'NodeGroupOutput',4420 if s.medium=='COMIC' else 1840,940)
    if trace:
        col=reflow.finish(g,s,trace,col)
        g.links.new(trace[0],out.inputs[1])
    g.links.new(col,out.inputs[0])

def make_color(t,base,tree,category,s,x,y):
    p=LOOKS[category]
    group=new(t,'ShaderNodeGroup',x,y,p.label)
    group.node_tree=tree
    group.name='Dawn Ink'
    group.width=218
    group.use_custom_color=True
    group.color=(.09,.29,.36)
    put(t,group.inputs[0],base)
    flat=category in {'SKY','INK','EXPRESSION','EMISSION'}
    mult={'COOL':(.89,.98,1.1),'WARM':(1.12,.94,.88),'NATURAL':(1,1,1)}[s.palette]
    tint=[1 if flat else max(.02,1+(v*w-1)*s.shadow) for v,w in zip(p.tint,mult)]
    values=[(*tint,1),p.bright,s.threshold+p.bias,p.rim*s.rim,
            p.spec*s.spec,p.ink*s.ink,s.fog if category in ENV else 0.]
    if flat:
        values[:6]=[(1,1,1,1),1.,0.,0.,0.,0.]
    if category=='FACE' and s.mmd_face:
        depth=s.face_depth*s.shadow
        values[:6]=[tuple(max(.1,1.-(1.-v)*depth) for v in s.face_tint)+(1.,),
                    1.,s.face_edge,0.,0.,0.]
    if category in {'SKIN','EYE','SCLERA','TEETH','MOUTH'}:
        values[3]=0.
        values[5]=0.
    if category=='SKIN':
        values[0]=tuple(1.+.68*(v-1.) for v in tint)+(1.,)
        values[1]=1.025
        values[2]-=.10
    if s.foil_zones and category in {'METAL','WEAPON','ACCESSORY','GEM'}:
        values[4]*=.24
        values[3]*=.62
    if category=='HAIR':
        values[1]=min(1.06,p.bright)
        values[3]*=.45
        values[5]*=.65
    for sock,val in zip(list(group.inputs)[1:],values):
        sock.default_value=val
    if group.inputs.get('高光色'):
        group.inputs['高光色'].default_value=(*s.hair_tint,1.) if category=='HAIR' else (1.,.87,.68,1.)
        group.inputs['墨线颜色'].default_value=(*s.ink_color,1.)
    return group.outputs[0]

def stable_coverage(mat,bsdf,category,s,x,y):
    """Make primary-ray coverage deterministic upstream of the depth pass.

    The MMD group already combines its texture mask, opacity and culling.
    Reuse that signal. Never change source texture pixels, solidify an invisible
    material, or threshold the intentionally alpha-blended eye/shade layers.
    """
    alpha=bsdf.outputs['Alpha']
    if not s.stable_alpha or mat.surface_render_method!='DITHERED':return alpha
    opacity=bsdf.inputs['Alpha']
    if opacity.is_linked or opacity.default_value<.965:return alpha
    allowed={'FACE','SKIN','EYE','SCLERA','HAIR','INK','TEETH','MOUTH','ACCESSORY','CLOTH'}
    if category not in allowed and not(category=='GENERAL' and opacity.default_value<.99999):return alpha
    tree=mat.node_tree
    animation=tree.animation_data
    if animation and (animation.action or animation.nla_tracks or
                      any(f.data_path==opacity.path_from_id('default_value') for f in animation.drivers)):
        return alpha
    # Preserve narrow lashes and authored contour lines. Hair has a separate
    # threshold because a feathered fringe is wider than an eyelash.
    value=s.strand_cut if category=='HAIR' else (.34 if category=='INK' else .46)
    gate=new(tree,'ShaderNodeMath',x,y,'稳定透明边缘 · 保留轮廓')
    gate.operation='GREATER_THAN'
    gate.inputs[1].default_value=value
    tree.links.new(alpha,gate.inputs[0])
    mat['_di_coverage']=value
    return gate.outputs[0]

def connect(mat,bsdf,output,tree,category,s):
    t=mat.node_tree
    x,y=output.location
    # Legacy MMD toon and sphere maps can already encode lighting. Attenuate only
    # constant factors on the copy, leaving animated links and the source intact.
    anim=t.animation_data
    if not (anim and (anim.action or anim.drivers or anim.nla_tracks)):
        for name in ('Toon Tex Fac','Sphere Tex Fac'):
            factor=bsdf.inputs.get(name)
            if factor and not factor.is_linked:
                strength=1.-s.map_relief
                if category=='FACE' and s.mmd_face:
                    strength=0.
                if name=='Sphere Tex Fac' and category not in {'FACE','SKIN','HAIR','CLOTH'}:
                    strength=1.
                if category in {'INK','EYE','SCLERA','EXPRESSION','TEETH','MOUTH'}:
                    strength=1.
                factor.default_value*=strength
    color=make_color(t,bsdf.outputs['Color'],tree,category,s,x+80,y+60)
    emi=new(t,'ShaderNodeEmission',x+360,y+60,'分色输出')
    t.links.new(color,emi.inputs[0])
    lp=new(t,'ShaderNodeLightPath',x+360,y+520,'保留间接光材质')
    blank=new(t,'ShaderNodeBsdfTransparent',x+360,y-145,'MMD 透明')
    cutout=new(t,'ShaderNodeMixShader',x+590,y-25,'保留 MMD Alpha')
    t.links.new(stable_coverage(mat,bsdf,category,s,x+350,y-350),cutout.inputs[0])
    t.links.new(blank.outputs[0],cutout.inputs[1])
    from . import hybrid
    phys_base=color.node.outputs.get('分离后发色') or bsdf.outputs['Color']
    result=hybrid.mmd(t,phys_base,color,emi.outputs[0],category,s,x,y)
    t.links.new(result,cutout.inputs[2])
    if result!=emi.outputs[0]:
        cutout.location.x+=380
        mat['_di_physical']=hybrid.amount(category,s)
    mix=new(t,'ShaderNodeMixShader',x+820,y+70,'相机可见')
    t.links.new(lp.outputs['Is Camera Ray'],mix.inputs[0])
    t.links.new(bsdf.outputs['Shader'],mix.inputs[1])
    t.links.new(cutout.outputs[0],mix.inputs[2])
    if result!=emi.outputs[0]:mix.location.x+=380
    output.location.x=x+(1425 if result!=emi.outputs[0] else 1045)
    t.links.new(mix.outputs[0],output.inputs['Surface'])
    for n in t.nodes:
        n.select=n==color.node
    t.nodes.active=color.node
