# SPDX-License-Identifier: GPL-3.0-or-later
"""Deterministic surface voxelization for animals, props and unsegmented rigs.
Rasterize the actual triangles in three dimensions. No billboard or fitted human mesh.
"""
import math
import numpy as np
from . import minisource as ms,miniature as mm,miniform as mf,reflow

def sampling(src):
    """Bound peak memory by streaming large triangles and grouping identical images."""
    v=src['v'];ind=src['ind'];mi=src['mi'];loops=src['loops']
    live=src['visible']
    used=v[np.unique(ind[live])]
    center=(used.min(0)+used.max(0))*.5
    q=(v-center).astype(np.float32)
    extent=max(float(np.max(np.linalg.norm((used-center)[:,:2],axis=1))*2),float(np.ptp(used[:,2])))
    if not math.isfinite(extent)or extent<1e-7:raise ValueError('体素尺寸无效')
    q/=extent
    buckets={}
    # Sort once instead of rescanning all triangles per slot.
    order=np.argsort(mi,kind='stable')
    ids,start,n=np.unique(mi[order],return_index=True,return_counts=True)
    for j,first,count in zip(ids,start,n):
        ask=order[first:first+count]
        ask=ask[live[ask]]
        if not len(ask):continue
        role,tex,alpha,col=src['slots'][j]
        buckets.setdefault(tex[0]if tex else None,[]).append((j,ask))
    stride=np.array([.16,.19,.23],np.float32)
    groups=[];bad=seen=total=0
    for image,block in buckets.items():
        field=None;encoded=False
        if image:
            try:
                field=ms.read_surface(image)
                encoded=not image.is_float and image.colorspace_settings.name in {'sRGB','sRGB - Texture','Utility - sRGB - Texture'}
                seen+=1
            except (ValueError,RuntimeError,MemoryError):bad+=1
        for j,faces in block:
            role,tex,alpha,raw=src['slots'][j]
            col=ms.srgb(raw)
            uv=src['uv'].get(tex[1]) if tex and field is not None else None
            pos=q[ind[faces]]
            edges=pos-np.roll(pos,1,axis=1)
            lengths=np.sqrt(np.max((edges**2).sum(2),axis=1))
            # Long, thin facets need a dense edge but not quadratic oversampling.
            levels=np.clip(np.ceil(lengths*162),1,180).astype(np.int32)
            levels=np.where(levels>16,((levels+3)//4)*4,levels)
            for step in np.unique(levels):
                active=faces[levels==step]
                i,k=np.triu_indices(int(step)+1)
                bc=(np.column_stack((step-k,k-i,i)).astype(np.float32)+stride)/(step+stride.sum())
                # Limit subsampling only on heavily tessellated entries.
                if len(bc)*len(active)>1800000:
                    bc=bc[::max(1,math.ceil(len(bc)*len(active)/1800000))]
                blocksize=max(1,192000//len(bc))
                for start in range(0,len(active),blocksize):
                    ii=active[start:start+blocksize]
                    xyz=q[ind[ii]]
                    normals=np.cross(xyz[:,1]-xyz[:,0],xyz[:,2]-xyz[:,0])
                    normals/=np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1.e-9)
                    # Quantized diffuse cue on the same surface for all viewing angles.
                    nlight=normals@np.array([-.42,-.56,.714],dtype=np.float32)
                    dot=np.repeat(nlight,len(bc))
                    pts=np.einsum('qa,fad->fqd',bc,xyz).reshape(-1,3)
                    if uv is not None:
                        pair=np.einsum('qa,fad->fqd',bc,uv[loops[ii]]).reshape(-1,2)
                        rgba=ms.sample(field,pair)
                        valid=rgba[:,3]>.33
                        if not valid.any():continue
                        pts=pts[valid];dot=dot[valid]
                        colors=rgba[valid,:3] if encoded else ms.srgb(rgba[valid,:3])
                    else:colors=np.broadcast_to(col,(len(pts),3))
                    total+=len(pts)
                    if total>8500000:raise ValueError('表面采样超出预算，请减少重叠面或只选择一个模型')
                    groups.append(np.column_stack((pts,colors,dot)).astype(np.float32,copy=False))
        del field
    if not groups:raise ValueError('没有可以转为立体像素的可见表面')
    src['texcount']=seen;src['unreadable']=bad
    src['surface']=np.concatenate(groups)
    src['diameter']=extent
    return src

def palette(rgb,count):
    """Variance-weighted median cut and three deterministic Lloyd iterations."""
    b=np.rint(np.clip(rgb,0.,1.)*31.).astype('i')
    keys,idx,mass=np.unique((b[:,0]*32+b[:,1])*32+b[:,2],return_inverse=True,return_counts=True)
    idx=idx.ravel()
    col=np.stack([np.bincount(idx,weights=c)/mass for c in rgb.T],1)
    mass=mass.astype(float)**.74
    items=[]
    def add(ids):
        x=col[ids];w=mass[ids]
        centre=np.average(x,axis=0,weights=w)
        var=(((x-centre)**2)*w[:,None]).sum(0)*[.94,1.18,.85]
        items.append((float(var.max()),int(var.argmax()),ids))
    add(np.arange(len(keys)))
    while len(items)<count:
        ix=max(range(len(items)),key=lambda i:items[i][0])
        score,dim,ids=items[ix]
        if score<.00001:break
        items.pop(ix)
        ix=ids[np.argsort(col[ids,dim],kind='stable')]
        cum=mass[ix].cumsum()
        cut=min(len(ix)-1,int(np.searchsorted(cum,cum[-1]/2))+1)
        add(ix[:cut]);add(ix[cut:])
    rgbmap=np.array([np.average(col[t],axis=0,weights=mass[t])for _,_,t in items])
    for iteration in range(4):
        dist=np.sum(col**2,axis=1)[:,None]+np.sum(rgbmap**2,axis=1)-2*col@rgbmap.T
        assign=dist.argmin(1)
        if iteration==3:break
        for i in range(len(rgbmap)):
            hit=assign==i
            if hit.any():rgbmap[i]=np.average(col[hit],axis=0,weights=mass[hit])
    return np.clip(np.rint(rgbmap*255),0,255).astype('uint8'),assign[idx]

def build(src,kind):
    size,pad,*_=mm.SCALE[kind]
    # Use three related color treatments: graphic, warm and detailed.
    budget={'PUFF':15,'CAMPUS':26,'DETAIL':54}[kind]
    xyzn=src['surface']
    span=(size-2*pad-1)
    ijk=np.rint(xyzn[:,:3]*span).astype(np.int32)+[size//2,size//2,size//2-pad]
    ijk[:,2]=np.maximum(ijk[:,2],0)
    address=(ijk[:,2]*size+ijk[:,1])*size+ijk[:,0]
    hist=np.bincount(address,minlength=size**3)
    occupied=np.flatnonzero(hist)
    samples=hist[occupied]
    unit=np.stack([np.bincount(address,weights=vals,minlength=size**3)[occupied]/samples for vals in xyzn[:,3:].T],1)
    cells=np.column_stack((occupied%size-size//2,occupied//size%size-size//2,occupied//(size*size))).astype('f')
    # Narrow color-aware smoothing inside the 6-neighborhood. Keep disconnected
    # ornaments, true negative space, eyes and silhouette strokes.
    grid=np.full(len(hist),-1,np.int32)
    grid[occupied]=np.arange(len(occupied))
    near=grid[(occupied[:,None]+np.array([-1,1,-size,size,-size*size,size*size]))%len(grid)]
    present=(near>=0)
    delta=np.maximum(0,1-np.max(abs(unit[near,:3]-unit[:,None,:3]),2)/.28)*present
    amount={'PUFF':.72,'CAMPUS':.44,'DETAIL':.19}[kind]
    strength=delta*amount
    orig=(unit+np.einsum('ij,ijc->ic',strength,unit[near]))/(1+strength.sum(1,keepdims=True))
    rgb=orig[:,:3];key=orig[:,3:4]
    # A simple painted key and cool bounce. Limit the effect on bright surfaces.
    bright=rgb@[.255,.63,.115]
    value=bright[:,None]
    shade=np.where(key>.54,1.10,np.where(key>-.08,1.,.87))
    sat={'PUFF':1.18,'CAMPUS':1.19,'DETAIL':1.11}[kind]
    contrast={'PUFF':1.06,'CAMPUS':1.14,'DETAIL':1.08}[kind]
    rgb=(value-.46)*contrast+.487+(rgb-value)*sat
    rgb=rgb*shade+(shade<1.)*np.array([.005,.015,.053])
    if kind=='PUFF':rgb=rgb*.962+np.array([.064,.034,.024])
    if kind=='DETAIL':rgb+=np.maximum(key-.58,0)*np.array([.11,.092,.058])
    take=(present.sum(1)>0)|(samples>1)
    if not take.any():take[:]=True
    # Suppress only completely buried cells. Exposed folds remain visible.
    take&=present.sum(1)<6
    cells=cells[take]
    if not len(cells) or len(cells)>150000:raise ValueError('表面体素数量超出支持范围')
    rgb=np.clip(rgb[take],.025,1.)
    pal,labels=palette(rgb,budget)
    tone=np.quantile(rgb,.18,axis=0)
    edge=np.clip(np.rint(tone*47+[22,20,34]),12,79)
    cols=np.vstack((pal,edge,[53,42,65]))
    colors=np.column_stack((cols,np.full(len(cols),255))).astype('uint8')
    piv=mf.pivots(kind)
    piv['body']=(0,0,size//2-pad)
    meta=dict(kind=kind,grid=size,bottom=pad,pivots=piv,ink=True,shape=True)
    return meta,{'body':(cells,labels.astype('uint8')[None,:])},colors,{'line':len(cols)-1,'edge':len(cols)-2}

def project_cells(ud,vd,depth,size,cx,sx,cy,sy):
    """True orthographic ray/cube coverage at pixel centres, including diagonal seams."""
    # Each projected unit cube is < 2 pixels wide and tall. Visit at most four centres.
    base_x=np.floor(ud).astype(np.int32)
    base_y=np.floor(vd).astype(np.int32)
    buffer=np.full(size*size,1.e5,np.float32)
    source=np.full(size*size,-1,np.int32)
    extx=(abs(cx)+abs(sx))*.5
    exty=(abs(cy)+abs(sy)*(abs(cx)+abs(sx)))*.5
    for i in range(2):
        x0=base_x+i
        u=x0-ud
        goodx=(abs(u)<=extx+1.e-6)
        if not goodx.any():continue
        for j in range(2):
            y0=base_y+j
            v=y0-vd
            pick=goodx&(abs(v)<=exty+1.e-6)
            if not pick.any():continue
            ix=np.flatnonzero(pick)
            a=u[ix];b=v[ix]
            low=np.full(len(ix),-4.,np.float32)
            high=-low
            for offset,speed in ((a*cx-b*sy*sx,cy*sx),(-a*sx-b*sy*cx,cy*cx),(b*cy,-sy)):
                if abs(speed)<1.e-7:
                    low[np.abs(offset)>.500001]=4
                else:
                    delta=math.copysign(.5,speed)
                    np.maximum(low,(-delta-offset)/speed,out=low)
                    np.minimum(high,(delta-offset)/speed,out=high)
            px=x0[ix]+size//2;py=y0[ix]+size//2
            ok=(low<=high+.000001)&(px>=0)&(py>=0)&(px<size)&(py<size)
            z=depth[ix[ok]]+low[ok]
            addr=px[ok]+py[ok]*size
            np.minimum.at(buffer,addr,z)
            win=z<=buffer[addr]+.000001
            source[addr[win]]=ix[ok][win]
    return buffer,source


