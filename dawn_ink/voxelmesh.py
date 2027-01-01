# SPDX-License-Identifier: GPL-3.0-or-later
"""Render-ready outer faces only. Cubic cells share corners inside each rigid part."""
import bpy,math
import numpy as np
from .voxelart import PIVOTS,LABELS,triplet
from .shaders import new
COLOR='Ink.Voxel'
DIRS=[((1,0,0),(0,1,0),(0,0,1),.845),((-1,0,0),(0,-1,0),(0,0,1),.916),
      ((0,1,0),(-1,0,0),(0,0,1),.957),((0,-1,0),(1,0,0),(0,0,1),1.),
      ((0,0,1),(1,0,0),(0,1,0),1.03),((0,0,-1),(1,0,0),(0,-1,0),.762)]
def surface(vox,table,pivot,scale=1.,source=None,sides=None,flat=False):
    def shift(a,b):return (a[0]+b[0],a[1]+b[1],a[2]+b[2])
    faces=[];points={};colors=[]
    lookup={k:np.array(triplet(v),dtype=np.float32)/255 for k,v in table.items()}
    for pt,name in vox.items():
        for axis,u,v,tint in DIRS:
            adj=shift(pt,axis)
            if adj in vox:continue
            paint=sides.get(pt,name) if sides and axis[0]!=0 else name
            ring=[]
            for a,b in ((-1,-1),(1,-1),(1,1),(-1,1)):
                s=(a*u[0],a*u[1],a*u[2])
                t=(b*v[0],b*v[1],b*v[2])
                pp=shift(adj,s);qq=shift(adj,t)
                key=shift(shift(pp,t),pt)
                ring.append(points.setdefault(key,len(points)))
                touches=int(pp in vox)+int(qq in vox)+int(shift(pp,t)in vox)
                colors.append((paint,1. if flat else tint*(1.-.042*touches)))
            faces.append(ring)
            if source is not None:source.append((pt,len(faces)-1,1. if flat else tint))
    vs=np.asarray(list(points.keys()),np.float32)*.5
    vs-=np.asarray(pivot,np.float32)
    vs*=scale
    rgb=np.array([lookup[c] for c,k in colors],np.float32)*np.array([k for c,k in colors],np.float32)[:,None]
    rgba=np.ones((len(rgb),4),np.float32)
    rgba[:,:3]=np.where(rgb>.04045,((rgb+.055)/1.055)**2.4,rgb/12.92)
    return vs,faces,rgba

def fabric(label,animated=False,flat=False):
    m=bpy.data.materials.new(label+' · 色卡')
    m.use_nodes=True
    g=m.node_tree;g.nodes.clear()
    a=new(g,'ShaderNodeVertexColor',-420,100,'体素色板与接触阴影')
    a.layer_name=COLOR
    color=a.outputs[0]
    if animated:
        key=new(g,'ShaderNodeAttribute',-920,-270,'表情 · 0 到 4')
        key.attribute_type='OBJECT'
        key.attribute_name='di_expression'
        for i,kind in enumerate(MOODS[1:]):
            xx=-365+i*228
            field=new(g,'ShaderNodeVertexColor',xx,-480,kind)
            field.layer_name=COLOR+'.'+kind
            cmp=new(g,'ShaderNodeMath',xx,-229,kind)
            cmp.operation='COMPARE'
            cmp.inputs[1].default_value=float(i+1)
            cmp.inputs[2].default_value=.45
            g.links.new(key.outputs['Fac'],cmp.inputs[0])
            mix=new(g,'ShaderNodeMixRGB',xx+220,128)
            g.links.new(cmp.outputs[0],mix.inputs[0])
            g.links.new(color,mix.inputs[1])
            g.links.new(field.outputs[0],mix.inputs[2])
            color=mix.outputs[0]
    # A gentle secondary tint follows the world axis as the character turns.
    # The body and face retain the same highlight ceiling in backlight.
    geom=new(g,'ShaderNodeNewGeometry',-20,615,'世界法线')
    proj=new(g,'ShaderNodeVectorMath',199,613,'像素主光')
    proj.operation='DOT_PRODUCT'
    proj.inputs[1].default_value=(-.48,-.53,.7)
    g.links.new(geom.outputs['Normal'],proj.inputs[0])
    shade=new(g,'ShaderNodeMapRange',405,640,'柔和的阶面反差')
    shade.interpolation_type='SMOOTHSTEP'
    for j,k in enumerate((-.58,.62,.781,1.02)):shade.inputs[j+1].default_value=k
    g.links.new(proj.outputs['Value'],shade.inputs[0])
    emm=new(g,'ShaderNodeEmission',735,121,'清晰像素')
    out=new(g,'ShaderNodeOutputMaterial',991,123)
    if not flat:g.links.new(shade.outputs[0],emm.inputs['Strength'])
    g.links.new(color,emm.inputs['Color'])
    g.links.new(emm.outputs[0],out.inputs['Surface'])
    m.diffuse_color=(.87,.68,.48,1.)
    return m

MOODS=('OPEN','WINK','JOY','CLOSED','SING')
def make(name,data,table,group,scale=.0375,variants=None,pivots=None,facets=None,flat=False,radiance=None):
    pivots=pivots or PIVOTS
    root=bpy.data.objects.new(name,None)
    group.objects.link(root)
    root.empty_display_type='PLAIN_AXES';root.empty_display_size=scale*2
    root['_di_voxel']='Dawn Ink 1'
    root['_di_voxel_unit']=scale
    mat=radiance[0] if radiance else fabric(name,flat=flat)
    items={}
    for key,cloud in data.items():
        if not cloud:continue
        face=bool(key=='head'and variants)
        src=[] if face or radiance else None
        vs,fs,col=surface(cloud,table,pivots[key],scale,src,facets,flat)
        # Part overlaps remain hidden while elbows and boots pivot. Never
        # leave two exposed, co-planar quads at identical depth.
        bias={'body':.0,'head':.006,'footL':.003,'footR':.003,'armL':.009,'armR':.009,'trail':.012}.get(key,
              {'fore':.014,'hand':.018,'shin':.005,'shoe':.008}.get(key[:-1],.004))
        vs+=scale*np.float32(bias)*np.array((.67,-.89,.97),np.float32)
        extra={'fore':'前臂','hand':'手掌','shin':'小腿','shoe':'鞋靴'}
        label=LABELS.get(key,extra.get(key[:-1],'分件')+' '+key[-1])
        mesh=bpy.data.meshes.new(name+' · '+label)
        mesh.from_pydata(vs,[],fs)
        mesh.update()
        attr=mesh.color_attributes.new(name=COLOR,type='BYTE_COLOR',domain='CORNER')
        attr.data.foreach_set('color',col.ravel())
        if radiance:
            from .aishader import UV
            atlas=radiance[1][key]
            uv=mesh.uv_layers.new(name=UV)
            values=np.repeat(np.asarray([atlas[pt]for pt,j,_ in src],np.float32),4,axis=0)
            uv.uv.foreach_set('vector',values.ravel())
        if face:
            for mood,delta in variants.items():
                layer=mesh.color_attributes.new(name=COLOR+'.'+mood,type='BYTE_COLOR',domain='CORNER')
                rgb=col.copy()
                for pt,j,amount in src:
                    if pt in delta:
                        data1=np.array(triplet(table[delta[pt]]),np.float32)*(amount/255)
                        rgb[4*j:4*j+4,:3]=np.where(data1>.04045,((data1+.055)/1.055)**2.4,data1/12.92)
                layer.data.foreach_set('color',rgb.ravel())
            mesh.color_attributes.active_color_index=0
            mesh.color_attributes.render_color_index=0
        mesh.materials.append(fabric(name+' · 表情',True,flat) if face else mat)
        ob=bpy.data.objects.new(mesh.name,mesh)
        group.objects.link(ob)
        items[key]=ob
        ob['_di_grid_part']=key;ob['_di_voxels']=len(cloud)
        ob.parent=root
        ob['_di_pin']=list(pivots[key])
        if face:
            ob['di_expression']=0
            ob.id_properties_ui('di_expression').update(min=0,max=len(MOODS)-1,description='0 自然 / 1 单眼笑 / 2 开心 / 3 闭眼 / 4 轻唱')
        ob.location=tuple((float(p)+(.5 if i==2 else 0.))*scale for i,p in enumerate(pivots[key]))
    return root,items
