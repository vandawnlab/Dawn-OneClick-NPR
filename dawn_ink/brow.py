# SPDX-License-Identifier: GPL-3.0-or-later
"""Project copies of the deformed brow strokes onto the visible fringe.

The hair remains opaque in Z; only the additional ink is alpha blended.
"""
import bpy
from . import convert,tune,portrait
from .shaders import put,new

def overlay(source,s):
    mat=source.copy()
    try:
        mat.name='DI · 透眉 '+source.name
        mat.use_fake_user=False
        mmd,out,reason=convert.inspect(mat)
        if reason or not mmd or not mmd.outputs.get('Color') or not mmd.outputs.get('Alpha'):
            raise ValueError('透眉需要可读取颜色与透明度的眉睫材质')
        tree=mat.node_tree
        tune.create(tree,s,'BROW',None)
        p=portrait.Graph(tree,out.location.x+180,out.location.y+1500)
        m=p.math
        view=p.node('ShaderNodeNewGeometry','朝向').outputs['Incoming']
        facing=p.vec('DOT_PRODUCT',p.world(p.attr('di_forward_05')),view)
        front=p.ramp(facing,.72,.96,'仅正面与轻侧视可见')
        _,y,_=p.split(p.attr('di_iris_04'))
        region=p.ramp(y,1.07,1.28,'眉毛 / 眼睫')
        strength=p.mix(tune.val(tree,s,'eye_visibility'),tune.val(tree,s,'brow_visibility'),region)
        alpha=m('MULTIPLY',m('MULTIPLY',front,strength),p.attr('di_brow_hit_05','Fac'))
        alpha=m('MULTIPLY',p.node('ShaderNodeLightPath','相机可见').outputs['Is Camera Ray'],alpha)
        alpha=m('MULTIPLY',alpha,mmd.outputs['Alpha'])
        paint=p.node('ShaderNodeEmission','原眉睫色')
        put(tree,paint.inputs[0],mmd.outputs['Color'])
        blank=p.node('ShaderNodeBsdfTransparent')
        mix=p.node('ShaderNodeMixShader','透眉层')
        for socket,val in zip(mix.inputs,(alpha,blank.outputs[0],paint.outputs[0])):put(tree,socket,val)
        put(tree,out.inputs['Surface'],mix.outputs[0])
        out.location.x+=2340
        mat.surface_render_method='BLENDED'
        mat.use_transparency_overlap=False
        mat.use_backface_culling=False
        mat['_di_brow']=True
        return mat
    except Exception:
        bpy.data.materials.remove(mat)
        raise

def project(g,geo,ob,hairs,s,forward,span):
    strokes=[]
    for i,slot in enumerate(ob.material_slots):
        base=slot.material
        if convert.managed(base):base=base.get(convert.SOURCE)
        if not base or not base.node_tree:continue
        if not any(x in base.name.lower() for x in ('眉','睫','lash','brow','まゆ','マユ','アイライン')):continue
        mmd,_,issue=convert.inspect(base)
        if issue or not mmd or mmd.type!='GROUP' or not mmd.outputs.get('Alpha') or not mmd.outputs.get('Color'):continue
        strokes.append((i,base))
    if not strokes:return geo
    count=0
    def node(typ,label=''):
        nonlocal count
        count+=1
        return new(g,typ,-3620+(count%13)*235,-9400-(count//13)*390,label)
    def setval(n,k,a):put(g,n.inputs[k],a)
    def vec(op,a,b):
        n=node('ShaderNodeVectorMath')
        n.operation=op
        setval(n,0,a);setval(n,'Scale' if op=='SCALE' else 1,b)
        return n.outputs[0]
    def mathnode(op,a,b):
        n=node('ShaderNodeMath')
        n.operation=op
        setval(n,0,a);setval(n,1,b)
        return n.outputs[0]
    def part(indices,label):
        idx=node('GeometryNodeInputMaterialIndex').outputs[0]
        field=None
        for i in indices:
            f=mathnode('COMPARE',idx,i)
            f.node.inputs[2].default_value=.01
            field=f if field is None else mathnode('MAXIMUM',field,f)
        group=node('GeometryNodeSeparateGeometry',label)
        group.domain='FACE'
        setval(group,'Geometry',geo);setval(group,'Selection',field)
        return group.outputs['Selection']
    bangs=part(hairs,'头发遮挡面')
    join=node('GeometryNodeJoinGeometry','眉睫随表情投到发片上')
    setval(join,0,geo)
    for i,(slot,base) in enumerate(strokes):
        mat=overlay(base,s)
        g['_di_brow_mat_'+str(i)]=mat
        curve=part((slot,),'提取眉睫')
        subdiv=node('GeometryNodeSubdivideMesh','投影边缘细分')
        setval(subdiv,'Mesh',curve);setval(subdiv,'Level',2)
        pos=node('GeometryNodeInputPosition').outputs[0]
        length=mathnode('MULTIPLY',span,.68)
        start=vec('ADD',pos,vec('SCALE',forward,length))
        cast=node('GeometryNodeRaycast','寻找眉睫前方发片')
        cast.data_type='FLOAT'
        for k,v in (('Target Geometry',bangs),('Source Position',start),
                    ('Ray Direction',vec('SCALE',forward,-1.)),('Ray Length',length)):setval(cast,k,v)
        hit=cast.outputs['Is Hit']
        store=node('GeometryNodeStoreNamedAttribute','前发片遮挡强度')
        store.data_type='FLOAT';store.domain='POINT'
        for k,v in (('Geometry',subdiv.outputs[0]),('Name','di_brow_hit_05'),('Value',hit)):setval(store,k,v)
        move=node('GeometryNodeSetPosition','跟随遮挡面')
        setval(move,'Geometry',store.outputs[0]);setval(move,'Selection',hit)
        setval(move,'Position',cast.outputs['Hit Position'])
        setval(move,'Offset',vec('SCALE',forward,mathnode('MULTIPLY',span,.0065)))
        assign=node('GeometryNodeSetMaterial','局部透眉')
        setval(assign,'Geometry',move.outputs[0]);setval(assign,'Material',mat)
        setval(join,0,assign.outputs[0])
    g['_di_brow_count']=len(strokes)
    return join.outputs[0]
