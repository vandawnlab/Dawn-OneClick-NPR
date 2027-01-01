# SPDX-License-Identifier: GPL-3.0-or-later
"""Orthographic software projection of a three-dimensional character on its source grid."""
import math
import numpy as np
from . import miniform as mf,voxelart as va
from .pixelart import write_png
MOODS=('OPEN','WINK','JOY','CLOSED','SING')
NEIGHBOURS=((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,-1),(0,0,1))

def shell(p):
    return [k for k in p if any((k[0]+a,k[1]+b,k[2]+c) not in p for a,b,c in NEIGHBOURS)]

def pack(parts,table,cut,variants=None):
    palette=list(table)
    colors=np.array([(*va.triplet(table[k]),255)for k in palette],dtype=np.uint8)
    index={k:i for i,k in enumerate(palette)}
    arrays={}
    for key,p in parts.items():
        if not p:continue
        keys=shell(p)
        cells=np.array(keys,dtype=np.float32)
        ids=np.array([index[p[k]]for k in keys],dtype=np.uint8)
        cols=[ids]
        if key=='head' and variants:
            for v in variants:
                cols.append(np.array([index[v.get(k,p[k])] for k in keys],dtype=np.uint8))
        arrays[key]=cells,np.array(cols)
    return (cut,arrays,colors,index)

def build(cut,hair,outfit,hat,table,expressions=True):
    variants=[]
    parts=mf.figure(cut,hair,outfit,hat)
    if expressions:
        for e in MOODS[1:]:
            m=mf.Mini(cut)
            mf.head(m,hair,hat,e)
            variants.append(m.parts['head'])
    return pack(parts,mf.shades(table,cut),cut,variants)

def rot(a,axis):
    c,s=math.cos(a),math.sin(a)
    return np.roll(np.roll(np.array([[1,0,0],[0,c,-s],[0,s,c]],dtype=np.float32),axis,axis=0),axis,axis=1)

def animate(cut,t=0.,step=0.,turn=0.):
    stride=math.sin(t)*step
    lift=abs(stride)*(.48 if cut=='PUFF' else .75 if cut=='CAMPUS' else 1.25)
    state={}
    for key in mf.pivots(cut):
        s=-1 if key.endswith('L') else 1
        rt=(0,0,0);off=(0,0,lift)
        if key=='head':
            rt=(.031*math.cos(2*t)*step,.02*stride,turn-.046*stride)
        if key.startswith('arm'):rt=(s*.39*stride,0,0)
        if key.startswith('foot'):
            rt=(-s*.32*stride,0,0)
            off=(0,0,lift*.25+max(0,s*stride)*(.61 if cut!='DETAIL'else 1.36))
        if key=='trail':rt=(.06*abs(stride),.05*stride,0)
        state[key]=(rt,off)
    return state

def qweight(yaw):
    t=max(0.,min(1.,(45.-abs(abs(math.remainder(yaw,360))-45.)-6.)/26.))
    return t*t*(3.-2.*t)

def project(pkg,angle=0.,pitch=0.,mood=0,pose=None,ink=True,internal=True):
    cut,arrays,colors,index=pkg
    if isinstance(cut,dict) and cut.get('directional'):
        from . import aiproject
        return aiproject.draw(pkg,angle,pitch,pose)
    size=mf.SIZES[cut] if isinstance(cut,str) else cut['grid']
    u=size//2;v0={'DETAIL':3,'CAMPUS':2,'PUFF':6}[cut] if isinstance(cut,str) else cut['bottom']
    center=size/2-v0
    pv=mf.pivots(cut) if isinstance(cut,str) else cut['pivots']
    coords=[];ids=[];sides=[]
    tangent=cut.get('facets') if isinstance(cut,dict) else None
    layers=cut.get('obliques') if isinstance(cut,dict) else None
    qids=[];qmix=[]
    bound=bool(isinstance(cut,dict) and cut.get('articulated') and pose)
    axes=[];part_ids=[];eye_frame=None
    for k,(cells,col) in arrays.items():
        if layers:
            rel=math.remainder(angle+(math.degrees(pose[k][0][2]) if pose else 0.),360.)
            q=layers.get(k)
            if q is None:qids.append(col[0]);qmix.append(np.zeros(len(cells),np.float32))
            else:
                qids.append(q[int(rel>0),mood if q.shape[1]>mood else 0])
                qmix.append(np.full(len(cells),qweight(rel),np.float32))
        if pose:
            angles,offset=pose[k]
            A=rot(angles[2],2)@rot(angles[1],1)@rot(angles[0],0)
            origin=np.array(pv[k],dtype=np.float32)
            cells=(cells-origin)@A.T+origin+np.array(offset,dtype=np.float32)
            if bound:
                if k=='head':
                    face_basis=A
                    face_pos=origin+np.array(offset,np.float32)-A@origin
                part_ids.append(np.full(len(cells),len(axes),np.int16))
                axes.append(A)
        coords.append(cells)
        if tangent:sides.append(tangent[k])
        ids.append(col[mood if len(col)>mood else 0])
    ids=np.concatenate(ids)
    x,y,z=np.concatenate(coords).T
    a,b=math.radians(angle),math.radians(pitch)
    cx,sx=math.cos(a),math.sin(a);cy,sy=math.cos(b),math.sin(b)
    ud=x*cx-y*sx
    yd=y*cx+x*sx
    vd=(z-center)*cy+yd*sy
    depth=yd*cy-(z-center)*sy
    if bound:
        from . import gridcast
        view=gridcast.camera(cx,sx,cy,sy)
        zbuf,owner,side,framing=gridcast.project(ud,vd,depth,size,[view@R for R in axes],np.concatenate(part_ids))
        if 'head'in arrays:eye_frame=gridcast.eyes(view@face_basis,view@(face_pos-[0,0,center]),framing)
        where=np.flatnonzero(owner>=0)
        visible=owner[where]
        hit=ids[visible]
        if tangent:
            surface=np.concatenate(sides)[visible]
            hit=np.where(side[where]&(surface>=0),surface,hit)
        screen=np.zeros((size*size,4),np.uint8)
        primary=colors[hit]
        if layers:
            amt=np.concatenate(qmix)[visible,None]
            alt=colors[np.concatenate(qids)[visible]]
            primary=np.floor(primary*(1.-amt)+alt*amt+.5).astype(np.uint8)
        screen[where]=primary
        return finish(pkg,screen,zbuf,size,angle,pitch,pose,ink,internal,mood,visible,where,eye_frame)
    xx=np.floor(ud+.5).astype(np.int32)+u
    yy=np.floor(vd+.5).astype(np.int32)+u
    ok=(xx>=0)&(xx<size)&(yy>=0)&(yy<size)
    where=(yy*size+xx)[ok]
    du=xx-u-ud
    dx=(-.5-np.sign(sx)*cx*du)/max(.00001,abs(sx))
    dy=(-.5+np.sign(cx)*sx*du)/max(.00001,abs(cx))
    if tangent:
        side=np.concatenate(sides)
        ids=np.where((dx>dy)&(side>=0),side,ids)
    depth=depth[ok]+np.maximum(dx[ok],dy[ok])+.012*np.abs(du[ok])
    colors1=ids[ok]
    zbuf=np.full(size*size,1.e5,dtype=np.float32)
    np.minimum.at(zbuf,where,depth)
    sel=depth<=zbuf[where]+.00001
    screen=np.zeros((size*size,4),np.uint8)
    primary=colors[colors1[sel]]
    if layers:
        mask=np.flatnonzero(ok)[sel]
        amt=np.concatenate(qmix)[mask,None]
        alt=colors[np.concatenate(qids)[mask]]
        primary=np.floor(primary*(1.-amt)+alt*amt+.5).astype(np.uint8)
    screen[where[sel]]=primary
    if isinstance(cut,dict) and cut.get('shape'):
        from . import shapegrid
        true_depth=yd*cy-(z-center)*sy
        zbuf,owner=shapegrid.project_cells(ud,vd,true_depth,size,cx,sx,cy,sy)
        screen.fill(0)
        win=owner>=0
        screen[win]=colors[ids[owner[win]]]
    return finish(pkg,screen,zbuf,size,angle,pitch,pose,ink,internal,mood,np.flatnonzero(ok)[sel],where[sel])

def finish(pkg,screen,zbuf,size,angle,pitch,pose,ink,internal,mood,visible,where,eye_frame=None):
    cut,arrays,colors,index=pkg
    layers=cut.get('obliques') if isinstance(cut,dict) else None
    d=zbuf.reshape(size,size)
    screen=screen.reshape(size,size,4)
    inside=d<1.e4
    rim=np.zeros_like(inside)
    cutline=np.zeros_like(inside)
    near=np.full_like(d,1.e5)
    for ax in range(2):
        for j in (-1,1):
            dn=np.roll(d,j,axis=ax)
            rim|=(dn<1.e4)
            near=np.minimum(near,dn)
    # Fill isolated pinholes between angled voxels, never bridge open gaps.
    if pitch or pose or (isinstance(cut,dict) and (cut.get('gaze') or cut.get('shape'))):
        count=sum(np.roll(inside,j,axis=ax).astype(np.int8)for ax in range(2)for j in (-1,1))
        hole=(~inside)&(count==4)
        if hole.any():
            for ax in range(2):
                for j in (-1,1):
                    dn=np.roll(d,j,axis=ax)
                    mask=hole&(near==dn)
                    screen[mask]=np.roll(screen,j,axis=ax)[mask]
            d[hole]=near[hole];inside|=hole
    if isinstance(cut,dict) and cut.get('tidy',True):
        screen=tidy_pixels(screen,d,angle,pitch,pose is not None,qweight(angle) if layers else 0.)
        inside=screen[:,:,3]>0
        if cut.get('gaze'):
            edge=inside&(near<1.e4)&(d-near>(3.85 if size==96 else 3.11))
            screen[edge,:3]=np.rint(screen[edge,:3]*.67+np.array([56,38,66])*.33).astype(np.uint8)
    if isinstance(cut,dict) and cut.get('iris') and 'head' in arrays:
        from . import iris
        start=0
        for k,(v,_) in arrays.items():
            if k=='head':break
            start+=len(v)
        iris.apply(visible,where,screen,v,size,start,len(v),pose,angle,cut['iris'],cut['kind'],mood,cut.get('gaze'),eye_frame)
    if eye_frame:
        from . import gridcast
        inside=gridcast.connected(inside)
        screen[~inside]=0
        rim=np.zeros_like(inside)
        for ax in (0,1):
            for j in (-1,1):rim|=np.roll(inside,j,axis=ax)
    if internal or isinstance(cut,dict) and cut.get('shape'):
        cutline=inside&(d-near>(6.1 if size>70 else 4.2))
        if isinstance(cut,dict) and cut.get('shape'):
            support=sum(np.roll(cutline.astype(np.uint8),(i,j),axis=(0,1))for i,j in
                ((-1,0),(1,0),(0,-1),(0,1),(-1,-1),(1,1),(-1,1),(1,-1)))
            cutline&=support>=2
        screen[cutline,:3]=(screen[cutline,:3]*.61+colors[index['line'],:3]*.39+.5).astype(np.uint8)
    if ink:screen[rim&~inside]=colors[index['edge']]
    return screen

def pack_rgb(parts,meta,changes=None,tangent=None):
    table={'line':'462d39','edge':'38232e'}
    for k,p in parts.items():
        for c in p.values():table[c]=c
    for variant in changes or []:
        for c in variant.values():table[c]=c
    if tangent:
        meta['facets']={}
        for v in tangent.values():table[v]=v
    names=list(table)
    colors=np.array([(*va.triplet(table[k]),255) for k in names],np.uint8)
    indices={key:i for i,key in enumerate(names)}
    arrays={}
    for key,part in parts.items():
        if not part:continue
        ids=list(part)
        if tangent:meta['facets'][key]=np.array([indices[tangent[q]] if q in tangent else -1 for q in ids],np.int32)
        cells=np.array(ids,np.float32)
        result=[[indices[part[p]]for p in ids]]
        if key=='head'and changes:
            for v in changes:result.append([indices[v.get(p,part[p])] for p in ids])
        arrays[key]=cells,np.array(result,np.uint32)
    return meta,arrays,colors,indices

def tidy_pixels(src,z,angle,pitch=0,animated=False,q=0.):
    # Work on the actual depth render; only reconnect narrow undersampled
    # seams. Suppress detached singletons and interior one-voxel ink dots.
    a=math.radians(angle)
    amount=max(abs(math.sin(2*a))**.72,min(1.,abs(pitch)/22.),.35 if animated else 0)
    pic=src.copy();inside=src[:,:,3]>0
    tmp=np.pad(src.astype(np.int16),((1,1),(1,1),(0,0)))
    shell=np.pad(z,1,constant_values=1.e5)
    group=[]
    Z=[]
    m=len(src)
    for i,j in ((1,0),(1,2),(0,1),(2,1),(0,0),(0,2),(2,0),(2,2)):
        group.append(tmp[i:i+m,j:j+m]);Z.append(shell[i:i+m,j:j+m])
    group=np.stack(group)
    present=group[:,:,:,3]>0
    count=np.sum(present,axis=0)
    orth=np.sum(present[:4],axis=0)
    pic[(count==0)&inside]=0
    if amount<.025:return pic
    good=present&(np.abs(np.stack(Z)-z[None,:,:])<3.6)
    n=np.sum(good,axis=0)
    rgb=group[:,:,:,:3]
    base=src[:,:,:3].astype(np.int16)
    means=np.sum(rgb*good[:,:,:,None],axis=0)/np.maximum(n,1)[:,:,None]
    jump=np.mean(means,axis=2)-np.mean(base,axis=2)
    similar=(np.max(np.abs(rgb-base[None,:,:,:]),axis=3)<64)&present
    ns=similar.sum(axis=0)
    # Compensate outlines projected into the interior at grazing angles.
    speck=inside&(count>=7)&(n>=4)&(ns<=2)&((jump>47)|(jump<-59))
    coef=amount*.84*(1.-q*.22)
    pic[speck,:3]=np.rint((1-coef)*base[speck]+coef*means[speck]).astype(np.uint8)
    if q>.08:
        # Only suppress stray interior keyline flecks, with the body holding
        # a stronger bias toward its dominant local value. Keep chromatic trim.
        chroma=np.ptp(base,axis=2)
        lone=inside&(count>=7)&(ns<=1)&(jump>70)&(chroma<86)
        pic[lone,:3]=np.rint(pic[lone,:3]*(1.-q*.52)+means[lone]*q*.52).astype(np.uint8)
    # A silhouette remains dark whenever a side face turns toward the eye.
    border=inside&(orth<4)
    strength=(1.-np.maximum(0,orth-2)*.35)*(.69+.23*q)*amount
    tint=np.array([58,39,57],np.float32)
    pic[border,:3]=np.rint(pic[border,:3]*(1-strength[border,None])+tint*strength[border,None]).astype(np.uint8)
    return pic
