# SPDX-License-Identifier: GPL-3.0-or-later
"""Local, scene-independent textured orthographic raster for the API reference.
No cameras, rigs, nodes, materials or render settings are created or changed.
"""
import numpy as np
from . import minisource as ms,reflow,pixelart as pa,aiplan as plan,minipixels as mp,voxelart as va

def bary(a,n):
    # Variable-size triangle boxes, with a fixed ceiling on the working set.
    lo=np.maximum(0,np.ceil(a[:,:,:2].min(axis=1)).astype(np.int32))
    hi=np.minimum(n-1,np.floor(a[:,:,:2].max(axis=1)).astype(np.int32))
    width=np.maximum(hi-lo+1,0);cnt=np.prod(width,axis=1)
    good=np.flatnonzero(cnt)
    if not len(good):return
    total=np.cumsum(cnt[good]);q=0
    if total[-1]>45000000:raise ValueError('当前网格重叠面过多，无法生成参考图')
    while q<len(good):
        j=max(q+1,np.searchsorted(total,total[q]+198000,side='right'))
        sub=good[q:j];q=j
        sizes=cnt[sub]
        ix=np.repeat(sub,sizes)
        off=np.arange(len(ix),dtype=np.int64)-np.repeat(sizes.cumsum()-sizes,sizes)
        x=lo[ix,0]+off%width[ix,0];y=lo[ix,1]+off//width[ix,0]
        x0,y0=a[ix,0,0],a[ix,0,1]
        x1,y1=a[ix,1,0]-x0,a[ix,1,1]-y0
        x2,y2=a[ix,2,0]-x0,a[ix,2,1]-y0
        d=x1*y2-y1*x2
        ok=np.abs(d)>1e-7
        denom=np.where(ok,d,1.)
        u=((x-x0)*y2-(y-y0)*x2)/denom
        v=(x1*(y-y0)-y1*(x-x0))/denom
        k=ok&(u>=-1e-5)&(v>=-1e-5)&(u+v<=1.00001)
        if k.any():
            weights=np.column_stack((1-u[k]-v[k],u[k],v[k])).astype(np.float32)
            yield ix[k],(x[k]+n*y[k]).astype(np.int32),weights

def views(src,n=448):
    V=src['v'].copy();V[:,:2]-=src['mid'][:2]
    ids=src['ind'];slots=src['slots'];loops=src['loops']
    finite=src['live']&~np.isin(np.array([k[0] for k in slots])[src['mi']],
                ['FOG','SHADOW','TRANSPARENT','EXPRESSION'])
    if not finite.any():raise ValueError('所选网格没有可见的角色面')
    verts=V[np.unique(ids[finite])]
    base=src['base'];top=src['apex'];unit=src['unit']
    h=max(1e-6,top-base)
    width=max(2*np.max(np.abs(verts[:,0])),2*np.max(np.abs(verts[:,1])),h)
    full=n*.91/width
    crop=n/(unit*2.64)
    axis=[]
    for i,angle in enumerate((*plan.SIX,315,0,45)):
        a=np.deg2rad(angle)
        tall=i<6
        gain=full if tall else crop
        zc=base+.5*h if tall else src['eyes']+.142*unit
        x,y,z=V.T
        xp=(np.cos(a)*x-np.sin(a)*y)*gain+(n-1)/2.
        zp=(z-zc)*gain+(n-1)/2.
        depth=(np.sin(a)*x+np.cos(a)*y)*gain
        axis.append(np.column_stack((xp,zp,depth)).astype(np.float32))
    depth=np.full((9,n*n),1.e10,np.float32)
    rgba=np.zeros((9,n*n,4),np.uint8)
    rgba[:,:,0:3]=[249,248,246];rgba[:,:,3]=255
    groups={}
    for k,(role,tex,alpha,color) in enumerate(slots):
        faces=np.flatnonzero((src['mi']==k)&finite)
        if len(faces):groups.setdefault(tex[0] if tex else None,[]).append((k,faces))
    missing=0;seen=0
    for image,entries in groups.items():
        field=None
        if image:
            try:field=ms.read_surface(image);seen+=1
            except (RuntimeError,ValueError,MemoryError):missing+=1
        encoded=bool(image and not image.is_float and image.colorspace_settings.name in {'sRGB','sRGB - Texture','Utility - sRGB - Texture'})
        for k,faces in entries:
            role,tex,alpha,col=slots[k]
            coords=src['uv'].get(tex[1] if tex else '')
            uv=coords[loops[faces]] if field is not None and coords is not None else None
            neutral=np.rint(ms.srgb(col)*255).astype(np.uint8)
            for i,ax in enumerate(axis):
                tri=ax[ids[faces]]
                for ix,where,a in bary(tri,n):
                    z=np.sum(tri[ix,:,2]*a,1)
                    if uv is not None:
                        pair=np.einsum('ij,ijk->ik',a,uv[ix])
                        rgba0=ms.sample(field,pair)
                        vis=rgba0[:,3]>.26
                        if not vis.any():continue
                        rgb=rgba0[vis,:3]
                        if not encoded:rgb=ms.srgb(rgb)
                        block=np.rint(np.clip(rgb,0.,1.)*255).astype(np.uint8)
                        z=z[vis];where=where[vis]
                    else:block=None
                    np.minimum.at(depth[i],where,z)
                    front=z<=depth[i,where]+1.e-5
                    rgba[i,where[front],:3]=block[front] if block is not None else neutral
        del field
    count=(depth<1.e9).sum(1)
    if np.any(count[:6]<n*n*.022):raise ValueError('部分视角过小，请仅选择角色主网格')
    # This is a local rendering of geometry only. No screen data or file metadata.
    board=rgba.reshape(3,3,n,n,4)[::-1].transpose(0,2,1,3,4).reshape(n*3,n*3,4)
    return pa.write_png(board),dict(textures=seen,missing=missing,visible=count.tolist())

def template(mode):
    # Neutral original mannequins for scale, orientation and cell-centre alignment.
    cols,rows,order=plan.layout(mode)
    w,h=1536,1024
    pixels=np.full((h,w,4),255,np.uint8)
    for key,locations in order.items():
        table=va.colours('787f90','a5acb6','606b7d','363e56')
        pkg=mp.build(key,'BOB','SAILOR','NONE',table,False)
        for idx,a in locations:
            q=mp.project(pkg,a,0,0,ink=True,internal=False)
            y,x=np.where(q[:,:,3]>0)
            x1,x2=x.min(),x.max()+1;y1,y2=y.min(),y.max()+1
            pic=q[y1:y2,x1:x2]
            scale=max(1,int(min(.88*(w/cols)/pic.shape[1],.87*(h/rows)/pic.shape[0])))
            pic=pic.repeat(scale,axis=0).repeat(scale,axis=1)
            ph,pw=pic.shape[:2]
            left=round(w*(idx%cols+.5)/cols-pw*.5);low=round(h*(rows-idx//cols-.5)/rows-ph*.5)
            dst=pixels[low:low+ph,left:left+pw]
            mask=pic[:,:,3]>0
            mono=pic[:,:,:3].astype(np.float32)@[.282,.558,.16]
            dst[mask,:3]=np.clip(mono[mask,None]*.79+np.array([34,38,46]),0,249).astype(np.uint8)
    return pa.write_png(pixels)

def render(ob,mode,src=None):
    from . import identity
    if src is None:src=ms.data(ob)
    if not src.get('human',True):
        src=dict(src)
        src['unit']=max(src['H']*.123,.000001)
        src['eyes']=src['base']+.865*(src['apex']-src['base'])
    board,info=views(src)
    info['traits']=identity.detect(ob,src)
    return board,template(mode),info
