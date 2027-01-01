# SPDX-License-Identifier: GPL-3.0-or-later
"""Deformed fringe → face visibility field. No callbacks, mesh edits or temporal cache."""
import bpy,math
from .shaders import new,put

ATTR='di_bangs_03'

def build(g,geo,indices,hairs,s,light,scale,forward=None,up=None,projection=None,external=(),preview=False):
    """Evaluate only receiver vertices. The occluder is a read-only geometry branch.

    Input vectors are in the receiver's local space. The shared length scale is
    a diagonal so the same settings apply to centimetre and metre characters.
    """
    source=s.bangs_object
    group=s.bangs_group.strip()
    stable=getattr(s,'motion_shadows',True)
    contact=None
    if not indices or not (source or group or hairs or external):
        return geo
    if forward is None: forward=(0.,-1.,0.)
    if up is None: up=(0.,0.,1.)
    def node(typ,x,y,label=''):
        return new(g,typ,x,y-(9900 if preview else 3100),label)
    def vec(op,x,y,a,b=None,label=''):
        n=node('ShaderNodeVectorMath',x,y,label)
        n.operation=op
        put(g,n.inputs[0],a)
        if b is not None:
            put(g,n.inputs['Scale'] if op=='SCALE' else n.inputs[1],b)
        return n.outputs[1 if op=='DOT_PRODUCT' else 0]
    def scalar(op,x,y,a,b,label=''):
        n=node('ShaderNodeMath',x,y,label)
        n.operation=op
        put(g,n.inputs[0],a)
        put(g,n.inputs[1],b)
        return n.outputs[0]
    def ramp(x,y,v,lo,hi,a,b,label):
        n=node('ShaderNodeMapRange',x,y,label)
        n.interpolation_type='SMOOTHSTEP'
        n.clamp=True
        for i,t in enumerate((v,lo,hi,a,b)): put(g,n.inputs[i],t)
        return n.outputs[0]
    def slots(numbers,x,y,label):
        index=node('GeometryNodeInputMaterialIndex',x,y-15).outputs[0]
        field=None
        for j,i in enumerate(dict.fromkeys(numbers)):
            n=node('ShaderNodeMath',x+190,y-200*j,label+' '+str(i))
            n.operation='COMPARE'
            put(g,n.inputs[0],index)
            n.inputs[1].default_value=i
            n.inputs[2].default_value=.01
            if field is None:
                field=n.outputs[0]
            else:
                gate=node('FunctionNodeBooleanMath',x+400,y-200*j,label)
                gate.operation='OR'
                put(g,gate.inputs[0],field)
                put(g,gate.inputs[1],n.outputs[0])
                field=gate.outputs[0]
        return field
    # No reliance on material datablock identities, which are changed during conversion.
    target=geo
    if source:
        ob=node('GeometryNodeObjectInfo',-1910,260,'独立刘海 · 相对坐标')
        ob.transform_space='RELATIVE'
        ob.inputs['Object'].default_value=source
        ob.inputs['As Instance'].default_value=False
        target=ob.outputs['Geometry']
    if external and not (source or group):
        merge=node('GeometryNodeJoinGeometry',-2360,970,'同骨架发片汇合')
        for part,(obj,numbers) in enumerate(external):
            y=1420-part*770
            objinfo=node('GeometryNodeObjectInfo',-3430,y,'同骨架发片 · '+obj.name)
            objinfo.transform_space='RELATIVE'
            objinfo.inputs['Object'].default_value=obj
            objinfo.inputs['As Instance'].default_value=False
            keep=node('GeometryNodeSeparateGeometry',-2660,y,'仅接入头发材质')
            keep.domain='FACE'
            put(g,keep.inputs['Geometry'],objinfo.outputs['Geometry'])
            put(g,keep.inputs['Selection'],slots(numbers,-3430,y-370,'外部发片'))
            put(g,merge.inputs[0],keep.outputs['Selection'])
        target=merge.outputs['Geometry']
        g['_di_external_count']=len(external)
        for k,(obj,numbers) in enumerate(external):
            g['_di_hair_source_'+str(k)]=obj
            g['_di_hair_slots_'+str(k)]=list(numbers)
        g['_di_fringe']='同骨架额前发片' if s.bangs_auto else '同骨架头发'
    if group or not source:
        if group:
            weight=node('GeometryNodeInputNamedAttribute',-1930,-110,'刘海顶点组')
            weight.data_type='FLOAT'
            weight.inputs['Name'].default_value=group
            sel=scalar('GREATER_THAN',-1720,-110,weight.outputs['Attribute'],.10,'筛选投影面')
        elif external:
            sel=1.
        else:
            sel=slots(hairs,-2020,-180,'发片')
        if not group and projection and s.bangs_auto and not source:
            # Evaluate on the hair faces after deformation. Discard back hair,
            # long side locks and strands below the brow area, even in one PMX slot.
            uv,xyz,extent,ceiling=projection
            def split(soc,j):
                a=node('ShaderNodeSeparateXYZ',-3350,j)
                put(g,a.inputs[0],soc)
                return a.outputs
            u,v,_=split(uv,-920)
            nasal=split(ceiling,-1180)[2]
            depth=split(xyz,-1390)[2]
            width=split(extent,-1610)[0]
            lateral=scalar('ABSOLUTE',-2820,-820,scalar('SUBTRACT',-3060,-840,u,.5),0)
            behind=scalar('DIVIDE',-2670,-1480,scalar('SUBTRACT',-2980,-1300,nasal,depth),width,'后发剔除')
            # A guard band keeps a long triangle from popping on and off
            # at its centre. The actual contribution is evaluated at the hit.
            gates=[(lateral,s.bangs_span*.5,.055,False,'限制侧发'),
                   (v,.245,.045,True,'排除低处发尾'),
                   (behind,s.bangs_reach,.047,False,'只取额前'),
                   (v,1.22,.057,False,'排除高处配件')]
            conditions=[]
            for k,(value,t,soft,inverse,title) in enumerate(gates):
                y=-770-k*260
                limit=t+((-1 if inverse else 1)*soft*1.6 if stable else 0.)
                conditions.append(scalar('GREATER_THAN' if inverse else 'LESS_THAN',-2300,y,value,limit,title))
                if stable:
                    fall=ramp(-2200,y-1350,value,t-soft,t+soft,float(not inverse),float(inverse),title+' · 平滑边缘')
                    contact=fall if contact is None else scalar('MULTIPLY',-2000+k*190,y-1230,contact,fall)
            for j,cond in enumerate(conditions):
                sel=scalar('MULTIPLY',-1950+j*200,-815-180*j,sel,cond)
            if not external:g['_di_fringe']='自动额前发片'
        cut=node('GeometryNodeSeparateGeometry',-1030,200,'仅作投影源')
        cut.domain='FACE'
        put(g,cut.inputs['Geometry'],target)
        put(g,cut.inputs['Selection'],sel)
        target=cut.outputs['Selection']
    if not g.get('_di_fringe'):
        g['_di_fringe']='顶点组' if group else ('独立网格' if source else '全部发片')
    # An optional render-only simple subdivision is AFTER head tracking. No
    # source indices, rig, UVs, shape keys or raw mesh data are rewritten.
    fine=0 if preview else {'ZERO':0,'ONE':1,'TWO':2}.get(getattr(s,'bangs_precision','ZERO'),0)
    remaining=None
    if fine and projection:
        isolate=node('GeometryNodeSeparateGeometry',-620,1940,'仅细分脸部接收面')
        isolate.domain='FACE'
        put(g,isolate.inputs['Geometry'],geo)
        put(g,isolate.inputs['Selection'],slots(indices,-1490,2200,'接收面'))
        remaining=isolate.outputs['Inverted']
        sub=node('GeometryNodeSubdivideMesh',-375,1940,'投影采样细分')
        put(g,sub.inputs['Mesh'],isolate.outputs['Selection'])
        sub.inputs['Level'].default_value=fine
        geo=sub.outputs['Mesh']
    # Blend in head-local forward/up to keep the graphic offset controllable.
    a=s.bangs_lift
    base=vec('SCALE',-1080,-160,light,1.-a)
    bend=vec('ADD',-1090,-490,vec('SCALE',-1300,-410,forward,.85*a),
             vec('SCALE',-1300,-640,up,.53*a),'向额前偏转')
    ray=vec('NORMALIZE',-650,-170,vec('ADD',-860,-230,base,bend),label='投影光向')
    front=vec('DOT_PRODUCT',-900,-820,forward,light,'抑制后发误投')
    fade=ramp(-665,-830,front,-.25,.24,0.,1.,'逆光时渐隐')
    pos=node('GeometryNodeInputPosition',-1080,290,'接收点').outputs[0]
    bias=scalar('MULTIPLY',-1090,85,scale,.00036,'偏移随尺寸')
    origin=vec('ADD',-655,295,pos,vec('SCALE',-860,68,ray,bias),'避免共面干扰')
    distance=scalar('MULTIPLY',-630,680,scale,s.bangs_range,'最长投影距离')
    fade_start=scalar('MULTIPLY',-420,680,distance,.70,'远端渐隐')
    samples=[(0.,0.,4.)]
    if not preview and s.bangs_feather>1.e-5:
        # A deterministic 3x3 tent kernel in the head frame. Angular and spatial
        # taps cover both distant hair and hair very close to the forehead.
        right=vec('NORMALIZE',-220,-840,vec('CROSS_PRODUCT',-430,-830,up,forward))
        spread=scalar('MULTIPLY',-230,-1080,scale,.115,'近端羽化半径')
        samples.extend((x,y,2. if x*y==0 else 1.) for x,y in
                       ((-1,0),(1,0),(0,-1),(0,1),(-1,-1),(-1,1),(1,-1),(1,1)))
        if stable:
            # Opposite pairs keep the centroid on the light. Staggered rings
            # prevent an entire row of rays from crossing a strand together.
            samples=[(0.,0.,1.15)]
            for count,radius,phase,w in ((6,.615,.213,1.),(10,1.315,.047,.54)):
                for k in range(count):
                    theta=k*math.tau/count+phase
                    samples.append((radius*math.cos(theta),radius*math.sin(theta),w))
    if not preview:g['_di_shadow_taps']=len(samples)
    total=sum(n for x,y,n in samples)
    contributions=[]
    for j,(h,v,w) in enumerate(samples):
        row=450-450*j
        direction=ray
        start=origin
        if j:
            f=s.bangs_feather
            shift=vec('ADD',265,row,vec('SCALE',50,row,right,h*f),
                      vec('SCALE',50,row-210,up,v*f))
            direction=vec('NORMALIZE',670,row,vec('ADD',470,row,ray,shift))
            start=vec('ADD',670,row-220,origin,vec('SCALE',470,row-220,shift,spread))
        cast=node('GeometryNodeRaycast',880,row,'刘海遮挡 '+str(j+1))
        cast.data_type='FLOAT'
        for name,sock in (('Target Geometry',target),('Source Position',start),
                          ('Ray Direction',direction),('Ray Length',distance)):
            put(g,cast.inputs[name],sock)
        weight=ramp(1090,row-70,cast.outputs['Hit Distance'],fade_start,distance,
                    w/total,0.,'距离衰减')
        visibility=cast.outputs['Is Hit']
        if contact is not None:
            put(g,cast.inputs['Attribute'],contact)
            visibility=scalar('MULTIPLY',1090,row+115,visibility,cast.outputs['Attribute'],'额前遮挡渐变')
        contributions.append(scalar('MULTIPLY',1300,row,visibility,weight))
    level=0
    while len(contributions)>1:
        values=[]
        for i in range(0,len(contributions),2):
            if i+1==len(contributions):values.append(contributions[i])
            else:
                values.append(scalar('ADD',1510+level*200,390-450*(i+.5)*(2**level),
                                     contributions[i],contributions[i+1]))
        contributions=values
        level+=1
    shadow=scalar('MULTIPLY',2330,170,contributions[0],fade,'遮挡覆盖率')
    if s.bangs_feather>.001 and s.stability>.02:
        # Resolve subpixel gaps between adjacent locks in the receiver's
        # topology. Keep the original geometric projection as the main term.
        lowpass=node('GeometryNodeBlurAttribute',2470,95,'投影邻域 · 抑制断点')
        lowpass.data_type='FLOAT'
        put(g,lowpass.inputs['Value'],shadow)
        lowpass.inputs['Iterations'].default_value=2 if fine else 1
        lowpass.inputs['Weight'].default_value=.87
        t=min(.89,s.stability*1.38)
        shadow=scalar('ADD',2780,95,
            scalar('MULTIPLY',2580,-120,shadow,1.-t),
            scalar('MULTIPLY',2580,-300,lowpass.outputs['Value'],t),'柔化发梢细碎投影')
    face=slots(indices,1590,1040,'脸部')
    onface=node('GeometryNodeFieldOnDomain',2260,980,'只计算脸部顶点')
    onface.data_type='BOOLEAN'
    onface.domain='FACE'
    put(g,onface.inputs['Value'],face)
    out=node('GeometryNodeStoreNamedAttribute',2550,730,'刘海独立投影 · 覆盖率')
    out.data_type='FLOAT'
    out.domain='POINT'
    out.inputs['Name'].default_value=ATTR
    put(g,out.inputs['Geometry'],geo)
    put(g,out.inputs['Selection'],onface.outputs[0])
    put(g,out.inputs['Value'],shadow)
    if remaining is not None:
        join=node('GeometryNodeJoinGeometry',2800,1030,'保留其他材质')
        put(g,join.inputs[0],remaining)
        put(g,join.inputs[0],out.outputs['Geometry'])
        return join.outputs['Geometry']
    return out.outputs['Geometry']
