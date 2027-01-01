# SPDX-License-Identifier: GPL-3.0-or-later
"""Native shader graphs for signed-distance facial shading and tangent highlights."""
import bpy
from .shaders import new,put
from . import headframe, tune

def builtin():
    # Exact Euclidean point-to-segment distance, signed across the vertical contour.
    # The cheek, nose, brow and jaw are intentionally independent of mesh normals.
    for img in bpy.data.images:
        if img.get('_di_contour')=='03a' and tuple(img.size)==(512,512):
            return img
    import numpy as np
    points=np.array([(.388,-.3),(.416,.025),(.45,.11),(.472,.18),(.50,.245),
        (.523,.29),(.528,.323),(.488,.35),(.446,.365),(.464,.390),
        (.511,.425),(.548,.445),(.57,.48),(.584,.53),(.562,.58),(.533,.64),
        (.515,.74),(.499,.86),(.465,1.3)],dtype=np.float32)
    p=(np.arange(512,dtype=np.float32)+.5)/512.
    x,y=np.meshgrid(p,p)
    dist=np.full_like(x,10.)
    for a,b in zip(points,points[1:]):
        vx,vy=b-a
        dx,dy=x-a[0],y-a[1]
        q=np.clip((vx*dx+vy*dy)/(vx*vx+vy*vy),0,1)
        np.minimum(dist,(dx-vx*q)**2+(dy-vy*q)**2,out=dist)
    side=np.interp(p,points[:,1],points[:,0])[:,None]-x
    v=np.clip(.5+np.copysign(np.sqrt(dist),side),0,1)
    pixels=np.ones((512,512,4),dtype=np.float32)
    pixels[:,:,:3]=v[:,:,None]
    img=bpy.data.images.new('Dawn Ink · 面部轮廓 SDF',width=512,height=512,alpha=False)
    img.colorspace_settings.name='Non-Color'
    img.pixels.foreach_set(pixels.ravel())
    img.update()
    img.pack()
    img['_di_contour']='03a'
    return img

class Graph:
    def __init__(self,g,x,y):
        self.g,self.x,self.y,self.i=g,x,y,0
    def node(self,typ,label=''):
        i=self.i
        self.i+=1
        return new(self.g,typ,self.x+240*(i%10),self.y-355*(i//10),label)
    def math(self,op,a,b=0.,label=''):
        n=self.node('ShaderNodeMath',label)
        n.operation=op
        put(self.g,n.inputs[0],a)
        put(self.g,n.inputs[1],b)
        return n.outputs[0]
    def vec(self,op,a,b=None,label=''):
        n=self.node('ShaderNodeVectorMath',label)
        n.operation=op
        put(self.g,n.inputs[0],a)
        if b is not None:put(self.g,n.inputs['Scale' if op=='SCALE' else 1],b)
        return n.outputs[1 if op in ('DOT_PRODUCT','LENGTH') else 0]
    def ramp(self,v,lo,hi,label=''):
        n=self.node('ShaderNodeMapRange',label)
        n.clamp=True
        n.interpolation_type='SMOOTHSTEP'
        for i,a in enumerate((v,lo,hi)):put(self.g,n.inputs[i],a)
        return n.outputs[0]
    def mix(self,a,b,f,label=''):
        n=self.node('ShaderNodeMix',label)
        n.data_type='FLOAT'
        for i,v in zip((0,2,3),(f,a,b)):put(self.g,n.inputs[i],v)
        return n.outputs[0]
    def attr(self,name,out='Vector'):
        n=self.node('ShaderNodeAttribute',name)
        n.attribute_name=name
        return n.outputs[out]
    def combine(self,x,y,z=0.):
        n=self.node('ShaderNodeCombineXYZ')
        for i,v in enumerate((x,y,z)):put(self.g,n.inputs[i],v)
        return n.outputs[0]
    def split(self,p):
        n=self.node('ShaderNodeSeparateXYZ')
        put(self.g,n.inputs[0],p)
        return n.outputs
    def world(self,v):
        n=self.node('ShaderNodeVectorTransform','头部 → 世界')
        n.vector_type='VECTOR'
        n.convert_from='OBJECT'
        n.convert_to='WORLD'
        put(self.g,n.inputs[0],v)
        return n.outputs[0]

def sun(g,s):
    from .sunlink import resolve,positional
    bound=resolve(s)
    g['_di_track_sun']=bool(bound)
    if not bound:return s.direction
    # Direct transform channel drivers work without loading any Python on reopen.
    local=positional(bound)
    g['_di_local_key']=local
    n=new(g,'ShaderNodeCombineXYZ',-2890,1750,'主光世界位置' if local else '太阳世界旋转')
    for i,name in enumerate(('LOC_X','LOC_Y','LOC_Z') if local else ('ROT_X','ROT_Y','ROT_Z')):
        d=n.inputs[i].driver_add('default_value').driver
        d.type='AVERAGE'
        t=d.variables.new()
        t.type='TRANSFORMS'
        v=t.targets[0]
        v.id=bound
        v.transform_type=name
        v.transform_space='WORLD_SPACE'
        if not local:v.rotation_mode='XYZ'
    from .sunlink import bind_paths
    bind_paths(g,{'sun_target':bound})
    if local:
        # For nearby lights, use the surface point in world space. Lighting
        # remains art-directed. Intensity/falloff is left to the physical lobe.
        pos=new(g,'ShaderNodeNewGeometry',-2890,1470,'当前表面位置')
        delta=new(g,'ShaderNodeVectorMath',-2640,1750,'表面指向主光')
        delta.operation='SUBTRACT'
        put(g,delta.inputs[0],n.outputs[0])
        put(g,delta.inputs[1],pos.outputs['Position'])
        unit=new(g,'ShaderNodeVectorMath',-2420,1750,'局部光源方向')
        unit.operation='NORMALIZE'
        put(g,unit.inputs[0],delta.outputs[0])
        return unit.outputs[0]
    r=new(g,'ShaderNodeVectorRotate',-2560,1750,'指向太阳')
    r.rotation_type='EULER_XYZ'
    r.inputs['Vector'].default_value=(0,0,1)
    put(g,r.inputs['Rotation'],n.outputs[0])
    return r.outputs[0]

def face(g,s,fallback,fit=None,source=headframe.LIGHT):
    sector=0 if source==headframe.LIGHT else (1 if source.endswith('fill') else 2)
    p=Graph(g,-2860+2700*sector,4240)
    m=p.math
    uvx,uvy,valid=p.split(p.attr(headframe.UV))
    if s.sdf_mode=='PROXY':return fallback,uvy
    lx,ly,lz=p.split(p.attr(source))
    if s.sdf_mode=='MAP':
        img=s.sdf_image
        uv=p.node('ShaderNodeTexCoord','活动渲染 UV').outputs['UV']
        x,y,_=p.split(uv)
        g['_di_face_mode']='自定义 UV'
    elif s.sdf_mode=='PROJECT':
        img=s.sdf_image
        x,y=uvx,m('SUBTRACT',uvy,tune.val(g,s,'sdf_y'))
        g['_di_face_mode']='自定义正投影'
    else:
        img=fit['image'] if fit and s.sdf_mode=='FIT' else builtin()
        g['_di_face_mode']='角色 SDF' if fit and s.sdf_mode=='FIT' else '内置 SDF'
        if fit and s.sdf_mode=='FIT':g['_di_face_id']=fit['signature']
        x,y=uvx,m('SUBTRACT',uvy,tune.val(g,s,'sdf_y'))
    def sample(u,label):
        coord=p.combine(u,y)
        tex=p.node('ShaderNodeTexImage',label)
        tex.image=img
        tex.extension='EXTEND'
        tex.interpolation='Linear'
        put(g,tex.inputs['Vector'],coord)
        return p.split(tex.outputs['Color'])
    dual=bool(img and img.get('_di_dual')) if s.sdf_mode=='FIT' else s.sdf_mode in {'PROJECT','MAP'} and s.sdf_rg
    if dual:
        a,b,_=sample(x,'SDF 2.0 · 左光 R / 右光 G')
        g['_di_dual']=True
        g['_di_face_mode']='双通道 SDF 2.0'
        if fit and fit.get('motion'):
            from . import expressions
            a,b=expressions.adjust(g,s,fit,a,b,x,y)
            g['_di_face_mode']='表情 SDF'
    else:
        a=sample(x,'左来光 · 距离场')[0]
        b=sample(m('SUBTRACT',1.,x),'右来光 · 水平镜像')[0]
    w=.025+.20*s.stability
    side=p.ramp(lx,-w,w,'避免正面光左右跳变')
    if s.sdf_mirror:a,b=b,a
    sdf=p.mix(a,b,side,'左右过渡')
    if s.sdf_reverse:sdf=m('SUBTRACT',1.,sdf)
    # Regularize the horizontal light length so zenith light cannot flip quadrants.
    length=p.vec('LENGTH',p.combine(lx,ly,.13+.12*s.stability))
    frontal=m('DIVIDE',ly,length)
    bias=m('MULTIPLY',lz,.038)
    angle=m('ARCCOSINE',frontal,0.,'正面光至背光的水平夹角')
    edge=m('ADD',m('ADD',m('SUBTRACT',tune.val(g,s,'sdf_offset'),.06),m('MULTIPLY',angle,1.12/3.141592653589793)),bias,'照明角阈值')
    d=m('SUBTRACT',sdf,edge)
    if g.get('_di_slot_11')=='FACE':
        param=p.node('NodeGroupInput','当前脸部材质')
        d=m('SUBTRACT',d,param.outputs['局部脸影'],'局部脸影分界')
    width=m('MAXIMUM',tune.val(g,s,'sdf_soft'),.018*s.stability)
    if getattr(s,'motion_shadows',True):
        # A direction close to the vertical has very little azimuthal signal.
        # Broaden that transition only, retaining the cel edge in side light.
        top=p.ramp(m('ABSOLUTE',lz),.77,.985,'顶光方位可信度')
        width=m('ADD',width,m('MULTIPLY',top,.039*s.stability),'抑制顶光下的阴影翻转')
    if source!=headframe.LIGHT:width=m('MAXIMUM',width,.057,'柔化次光源交界')
    shade=p.ramp(d,m('MULTIPLY',width,-1.),width,'SDF 明暗交界')
    return p.mix(fallback,shade,valid,'没有头部投影时回退'),uvy

def bangs(g,s,col,uvy,lit,coverage=None):
    p=Graph(g,180,2440)
    amount=p.attr(headframe.SHADOW,'Fac')
    level=tune.val(g,s,'bangs_height')
    upper=p.ramp(uvy,p.math('SUBTRACT',level,.12),p.math('ADD',level,.10),'下脸颊渐隐')
    x,_,ok=p.split(p.attr(headframe.UV))
    center=p.ramp(p.math('ABSOLUTE',p.math('SUBTRACT',x,.5)),.175,.065,'鼻梁中心')
    lift=p.math('MULTIPLY',center,p.math('MULTIPLY',ok,.081))
    boundary=p.math('ADD',level,lift)
    upper=p.math('MULTIPLY',upper,p.ramp(uvy,p.math('SUBTRACT',boundary,.051),p.math('ADD',boundary,.094),'保留眼下清晰度'))
    soft=p.ramp(amount,.055,.96,'投影覆盖')
    strength=p.math('MULTIPLY',upper,p.mix(soft,amount,s.stability))
    factor=p.math('MULTIPLY',strength,p.mix(.46,1.,lit),'防止暗部加倍')
    if coverage is not None:factor=p.math('MULTIPLY',factor,coverage,'补光柔化投影')
    n=p.node('ShaderNodeMixRGB','刘海投影单独着色')
    n.blend_type='MULTIPLY'
    put(g,n.inputs[0],p.math('MULTIPLY',factor,tune.val(g,s,'bangs_strength')))
    put(g,n.inputs[1],col)
    n.inputs[2].default_value=(*s.bangs_tint,1.)
    return n.outputs[0]

def anisotropy(g,s,N,H,ndh,base):
    p=Graph(g,-2870,-1180)
    m=p.math
    v=p.vec
    if s.hair_axis=='FLOW':
        axis=p.attr(headframe.FLOW)
        valid=m('GREATER_THAN',v('DOT_PRODUCT',axis,axis),.25)
        up=v('ADD',axis,v('SCALE',(0,0,1),m('SUBTRACT',1.,valid)))
        guide=p.world(up)
    else:
        tangent=p.node('ShaderNodeTangent','发片 UV 切线')
        tangent.direction_type='UV_MAP'
        guide=tangent.outputs[0]
        if s.hair_axis=='V':guide=v('CROSS_PRODUCT',N,guide)
    projected=v('CROSS_PRODUCT',N,v('CROSS_PRODUCT',guide,N))
    T=v('NORMALIZE',projected)
    valid=p.ramp(v('LENGTH',projected),.02,.19)
    th=v('DOT_PRODUCT',T,H,'切向半角 T · H')
    center=(.5-s.hair_line)*.83
    width=s.hair_width
    feather=.016+.060*s.stability
    def lobe(pos,w):
        a=m('ABSOLUTE',m('SUBTRACT',th,pos))
        return p.ramp(a,w+feather,w*.33,'沿发束的高光')
    main=lobe(center,width)
    second=lobe(center-.31,width*.42)
    both=m('ADD',main,m('MULTIPLY',second,.24))

    x,_,live=p.split(p.attr(headframe.UV))
    phase=m('ADD',m('MULTIPLY',x,58.),m('MULTIPLY',m('SINE',m('MULTIPLY',x,22.)),1.2))
    cut=p.ramp(m('SINE',phase),-.92,-.32,'分束亮带')
    both=m('MULTIPLY',both,p.mix(1.,cut,m('MULTIPLY',live,tune.val(g,s,'hair_break'))))
    facing=p.ramp(ndh,.35,.87,'背光侧衰减')
    return p.mix(base,m('MULTIPLY',both,facing),m('MULTIPLY',valid,tune.val(g,s,'hair_aniso')),'各向异性光带')

def detail(g,s,col,kind,face,ndh,direct=None):
    p=Graph(g,-1820,2190)
    m=p.math
    def layer(op,base,factor,tint,label):
        n=p.node('ShaderNodeMixRGB',label)
        n.blend_type=op
        for i,v in enumerate((factor,base,(*tint,1.))):put(g,n.inputs[i],v)
        return n.outputs[0]
    if kind=='FOIL':
        edge=p.ramp(face,.6,.18,'掠射反射')
        band=m('MULTIPLY',p.ramp(ndh,.54,.58),p.ramp(ndh,.77,.72))
        if direct is not None:band=m('MULTIPLY',band,direct)
        cut=layer('MULTIPLY',col,m('MULTIPLY',band,s.metal_steps),(.63,.6,.74),'金属暗带')
        k=m('MULTIPLY',m('MAXIMUM',edge,p.ramp(ndh,.85,.92)),s.metal_steps)
        if direct is not None:k=m('MULTIPLY',k,direct)
        return layer('ADD',cut,k,(.215,.204,.175),'金属亮面')
    x,y,valid=p.split(p.attr('di_eyes_03'))
    strength=m('MULTIPLY',valid,s.eye_depth)
    upper=m('MULTIPLY',strength,p.ramp(y,.34,.84))
    tint=(.61,.55,.76) if kind=='SCLERA' else (.48,.42,.69)
    shaded=layer('MULTIPLY',col,upper,tint,'上眼睑遮光')
    if kind=='SCLERA':return shaded
    low=m('MULTIPLY',strength,p.ramp(y,.37,.055))
    shaded=layer('ADD',shaded,low,(.042,.101,.133),'虹膜下缘透亮')
    x,y,ok=p.split(p.attr('di_iris_04'))
    # Coordinates are normalized per eye, anchored in the live, deformed head.
    # This leaves eyelashes and sclera intact, including baked eye glints.
    def radius(cx,cy):
        return p.vec('LENGTH',p.combine(m('SUBTRACT',x,cx),m('SUBTRACT',y,cy)))
    r=radius(.5,.5)

    pupil=p.ramp(r,.30,.064,'瞳孔径向渐变')
    shaded=layer('MULTIPLY',shaded,m('MULTIPLY',m('MULTIPLY',pupil,tune.val(g,s,'iris_gradient')),ok),(.37,.34,.55),'瞳孔层次')

    ring=p.ramp(r,.358,.49,'外圈压暗')
    shaded=layer('MULTIPLY',shaded,m('MULTIPLY',m('MULTIPLY',ring,tune.val(g,s,'iris_rim')),ok),(.28,.27,.49),'虹膜外圈')

    dist=radius(.5+s.glint_x,.5+s.glint_y)
    dot=p.ramp(dist,s.glint_size+.012,s.glint_size*.64,'眼神光')
    shaded=layer('MIX',shaded,m('MULTIPLY',m('MULTIPLY',dot,tune.val(g,s,'eye_glint')),ok),s.glint_tint,'独立眼神光')
    return shaded

def nose(g,s,col,lit,fit,direct=None):
    p=Graph(g,-2870,5320)
    m=p.math
    x,y,valid=p.split(p.attr(headframe.UV))
    lx,ly,lz=p.split(p.attr(headframe.LIGHT))
    # A small tapered wedge, growing on the side opposite the key.
    horizontal=m('ABSOLUTE',lx)
    vis=m('MULTIPLY',p.ramp(horizontal,.12,.74,'随侧光显现'),p.ramp(ly,-.16,.35))
    side=p.ramp(lx,-.095,.095)
    signed=m('SUBTRACT',fit['nx'],x)
    lateral=p.mix(m('MULTIPLY',signed,-1.),signed,side)
    size=s.nose_scale
    h=min(.043,max(.021,(fit['eye_y']-fit['ny'])*.286))*size
    w=min(.041,max(.022,.016+fit['relief']*.145))*size
    # Tilt the tip fractionally down under elevated light.
    center=m('SUBTRACT',fit['ny']+s.nose_y,m('MULTIPLY',lz,.009*size))
    v=m('DIVIDE',m('SUBTRACT',y,center),h)
    q=m('DIVIDE',lateral,w)
    left=m('ADD',m('MULTIPLY',v,.088),-.076)
    right=m('SUBTRACT',m('ADD',.42,m('MULTIPLY',horizontal,.334)),m('MULTIPLY',v,.565))
    a=m('SUBTRACT',q,left)
    b=m('SUBTRACT',right,q)
    foot=m('ADD',m('ADD',v,.41),m('MULTIPLY',q,.28))
    def smooth_min(x0,x1,k):
        h=m('MAXIMUM',m('SUBTRACT',k,m('ABSOLUTE',m('SUBTRACT',x0,x1))),0)
        return m('SUBTRACT',m('MINIMUM',x0,x1),m('MULTIPLY',m('MULTIPLY',h,h),.25/k))
    inside=smooth_min(smooth_min(a,b,.19),foot,.27)
    mark=p.ramp(inside,-.15,.089,'柔化鼻侧小块影')
    opacity=m('MULTIPLY',m('MULTIPLY',mark,tune.val(g,s,'nose_power')),m('MULTIPLY',valid,m('MULTIPLY',vis,p.mix(.31,1.,lit))))
    if direct is not None:opacity=m('MULTIPLY',opacity,direct,'主光关闭时隐藏鼻影')
    n=p.node('ShaderNodeMixRGB','独立鼻影')
    n.blend_type='MULTIPLY'
    for inp,val in zip(n.inputs,(opacity,col,(*s.nose_tint,1.))):put(g,inp,val)
    return n.outputs[0]

def paint(g,s,glint):
    p=Graph(g,720,-1850)
    m=p.math
    if s.hair_image:
        tex=p.node('ShaderNodeTexImage','自定义手绘高光遮罩')
        tex.image=s.hair_image
        uv=p.node('ShaderNodeTexCoord','发片 UV')
        put(g,tex.inputs['Vector'],uv.outputs['UV'])
        mono=p.node('ShaderNodeRGBToBW')
        put(g,mono.inputs[0],tex.outputs['Color'])
        mask=mono.outputs[0]
    else:
        # The painted strip is evaluated once in head space. Large hand-placed
        # lobes and short tapered cuts avoid a repeating pattern on the surface.
        x,y,valid=p.split(p.attr(headframe.UV))
        u=m('ADD',x,m('MULTIPLY',m('SUBTRACT',y,.71),.105))
        brush=p.node('ShaderNodeValToRGB','手绘发束宽窄与留白')
        ramp=brush.color_ramp
        ramp.interpolation='EASE'
        for e in ramp.elements:e.color=(.42,.42,.42,1.)
        for t,k in [(.046,.08),(.079,.98),(.13,.52),(.189,1.),(.242,.04),(.252,.88),(.318,1.),
                    (.327,.04),(.354,.12),(.432,.75),(.509,.98),(.528,.18),(.575,.63),
                    (.65,.99),(.673,.08),(.695,.85),(.74,.95),(.812,.06),(.873,.95),(.938,.49)]:
            ramp.elements.new(t).color=(k,k,k,1.)
        put(g,brush.inputs[0],u)
        mask=p.mix(1.,brush.outputs[0],valid)
        if s.hair_v2 and s.pen_enable:mask=p.mix(mask,1.,tune.val(g,s,'pen_mix'))
    if s.hair_reverse:mask=m('SUBTRACT',1.,mask)
    return m('MULTIPLY',glint,p.mix(1.,mask,tune.val(g,s,'hair_paint')),'遮罩只调节亮带')

def grading(g,s,col,lit,kind,N,L):
    p=Graph(g,-1780,-3220)
    m=p.math
    def mix(op,base,other,factor,title):
        n=p.node('ShaderNodeMixRGB',title)
        n.blend_type=op
        for socket,val in zip(n.inputs,(factor,base,other)):put(g,socket,val)
        return n.outputs[0]
    # World-space hemispheric ambient colour is distinct from the key-facing
    # plane. Only use the stable SDF on faces, never put nose normals back in.
    sky=p.mix(.6,1.,lit) if kind=='FACE' else p.ramp(p.vec('DOT_PRODUCT',N,(0.,0.,1.)),-.89,.94)
    weight=.45 if kind=='FACE' else 1.
    if s.bounce:
        amt=m('MULTIPLY',p.mix(1.,.52,lit),p.mix(.63,1.,sky))
        col=mix('MULTIPLY',col,(*s.bounce_color,1.),m('MULTIPLY',amt,s.bounce*weight),'环境染色')
    if s.fill_power:
        tone=mix('MIX',(*s.cool_fill,1.),(*s.warm_key,1.),lit,'冷补光与暖主光')
        col=mix('MULTIPLY',col,tone,s.fill_power*weight,'色温分区')
        k=m('MULTIPLY',m('SUBTRACT',1.,lit),s.fill_power*.064*weight)
        col=mix('ADD',col,(*s.cool_fill,1.),k,'暗面补光')
    return col
