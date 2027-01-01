# SPDX-License-Identifier: GPL-3.0-or-later
"""Camera-aware surface material. Each cell has its own texel for every heading.
The image contains colors indexed by voxel ID, not layers of sprite pictures.
"""
import bpy,math,tempfile
import numpy as np
from pathlib import Path
from . import pixelart as pa,aiproject as ap
from .shaders import new

UV='Ink.Cell'
HEADINGS=144

def bake(pkg,title):
    cut,parts,colors,index=pkg
    cells=sum(len(v[0]) for v in parts.values())
    w=max(256,2**int(math.ceil(math.log2(max(1.,math.sqrt(cells*HEADINGS))))))
    w=min(w,4096)
    rows=(cells+w-1)//w
    if rows*HEADINGS>8192:raise ValueError('体素数量超出方向色表容量，请降低图集复杂度')
    atlas=np.zeros((HEADINGS,rows*w,4),np.uint8)
    coords={};cursor=0
    for label,(xyz,table) in parts.items():
        start=cursor;cursor+=len(xyz)
        ids=np.arange(start,cursor)
        coords[label]=dict(zip(map(tuple,xyz.astype(int).tolist()),np.column_stack(((ids%w+.5)/w,(ids//w+.5)/(rows*HEADINGS))).astype(np.float32)))
    xyz,table=ap.flat(pkg)
    for j in range(HEADINGS):
        rgb,mask=ap.sample(pkg,None,xyz,table[0],colors,j*360./HEADINGS,0.)
        block=atlas[j,:cells]
        block[mask]=rgb[mask]
    with tempfile.TemporaryDirectory(prefix='ink-cells-')as td:
        path=Path(td)/'ink.png'
        path.write_bytes(pa.write_png(atlas.reshape(rows*HEADINGS,w,4)))
        image=bpy.data.images.load(str(path),check_existing=False)
        image.name=title+' · 方向色表'
        image.colorspace_settings.name='sRGB';image.alpha_mode='STRAIGHT'
        image.pack()
        image.filepath='//'+image.name+'.png'
    image['_di_baked_azimuths']=HEADINGS
    return shader(image,title),coords

def shader(img,name):
    mat=bpy.data.materials.new(name+' · 视角色板')
    mat.use_nodes=True
    g=mat.node_tree;g.nodes.clear()
    def add(t,x,y,title=''):return new(g,'ShaderNode'+t,x,y,title)
    def link(sock,target):g.links.new(sock,target)
    def calc(what,x,y,a,b,c=None):
        n=add('Math',x,y);n.operation=what
        for k,q in enumerate((a,b,c)):
            if q is None:continue
            if isinstance(q,(float,int)):n.inputs[k].default_value=q
            else:link(q,n.inputs[k])
        return n.outputs[0]
    geom=add('NewGeometry',-1390,380,'取景方向')
    trans=add('VectorTransform',-1180,380,'转换到分件坐标')
    trans.vector_type='VECTOR';trans.convert_from='WORLD';trans.convert_to='OBJECT'
    link(geom.outputs['Incoming'],trans.inputs[0])
    sep=add('SeparateXYZ',-970,380)
    link(trans.outputs[0],sep.inputs[0])
    x=calc('MULTIPLY',-760,540,sep.outputs['X'],-1.)
    y=calc('MULTIPLY',-760,320,sep.outputs['Y'],-1.)
    yaw=calc('ARCTAN2',-550,450,x,y)
    turn=calc('MULTIPLY_ADD',-340,450,yaw,HEADINGS/math.tau,.5)
    snap=calc('FLOOR',-130,450,turn,0.)
    f=calc('DIVIDE',80,450,snap,float(HEADINGS))
    shift=add('CombineXYZ',290,450,f'每 {360/HEADINGS:g}° 一档')
    link(f,shift.inputs[1])
    uv=add('UVMap',260,135,'每个体素的查色位置')
    uv.uv_map=UV
    plus=add('VectorMath',490,260);plus.operation='ADD'
    link(uv.outputs[0],plus.inputs[0]);link(shift.outputs[0],plus.inputs[1])
    tex=add('TexImage',710,260,'体素颜色与可见性')
    tex.image=img;tex.extension='REPEAT';tex.interpolation='Closest'
    link(plus.outputs[0],tex.inputs[0])
    emiss=add('Emission',1000,238)
    link(tex.outputs[0],emiss.inputs['Color'])
    void=add('BsdfTransparent',1000,38)
    mix=add('MixShader',1220,126)
    link(tex.outputs['Alpha'],mix.inputs[0]);link(void.outputs[0],mix.inputs[1]);link(emiss.outputs[0],mix.inputs[2])
    out=add('OutputMaterial',1420,126)
    link(mix.outputs[0],out.inputs['Surface'])
    mat['_di_directional']=HEADINGS
    return mat
