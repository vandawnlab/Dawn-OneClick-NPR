# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi-view material projection on articulated lofts. Convention X lateral,
Y depth (negative is front), Z up. All source rasters are read-only references.
Loft entries are (elevation measured down the drawing, X, Y, half-width, half-depth)."""
import numpy as np
from collections import defaultdict
import math

def surface_colour(tex,xx,yy,unit,opaque=False):
    """Collect 16 texture samples per potential surface cell."""
    h,w=tex.shape[:2]
    steps=np.array([-.355,-.121,.121,.355],dtype=np.float32)
    px=np.rint(xx[:,None,None]+steps[None,None,:]*unit).astype(np.int32)
    py=np.rint(yy[:,None,None]+steps[None,:,None]*unit).astype(np.int32)
    good=(px>=0)&(px<w)&(py>=0)&(py<h)
    c=tex[np.clip(py,0,h-1),np.clip(px,0,w-1)]
    coverage=(c[...,3]>100)&good
    rgb=c[...,:3].astype(np.float32)
    if not opaque:
        coverage&=(rgb.min(3)<231)|(np.ptp(rgb,axis=3)>23)
    cnt=np.sum(coverage,axis=(1,2))
    color=np.sum(rgb*coverage[...,None],axis=(1,2))/np.maximum(1,cnt[:,None])
    # The centre cluster keeps bright trim and thin strands distinct.
    center=tex[np.clip(np.rint(yy).astype(int),0,tex.shape[0]-1),
                     np.clip(np.rint(xx).astype(int),0,tex.shape[1]-1)]
    focus=((center[:,3]>130)&((center[:,:3].min(1)<235)|opaque))
    color[focus]=.34*color[focus]+.66*center[focus,:3]
    # Trace the enclosing keyline through white parts of the drawing.
    raw=np.mean(rgb,axis=(1,2))
    return cnt,color,raw

def scan(reference,coords,rows,unit,opaque=False):
    xx=np.tile(coords,len(rows));yy=np.repeat(rows,len(coords))
    cnt,color,raw=surface_colour(reference,xx,yy,unit,opaque)
    shape=(len(rows),len(coords))
    valid=(cnt>=5).reshape(shape)
    cols=color.reshape(*shape,3)
    # Enclosed voids are limited to small white fabric highlights. Wide negative
    # spaces between arms, curls and the torso stay open.
    if not opaque:
        for r,row in enumerate(valid):
            ids=np.flatnonzero(row)
            for a,b in zip(ids[:-1],ids[1:]):
                if 1<b-a<=3:
                    left=cols[r,a];right=cols[r,b]
                    if min(np.mean(left),np.mean(right))>=128 or np.max(left)>205 and np.max(right)>180:
                        raw_slice=raw.reshape(*shape,3)[r,a+1:b]
                        row[a+1:b]=True
                        cols[r,a+1:b]=raw_slice
    return valid,cols

def close_shape(mask,tex,margin=1):
    near=mask.copy();color=tex.copy()
    for step in range(1,margin+1):
        nxt=near.copy()
        for axis,sign in ((1,1),(1,-1),(0,1),(0,-1)):
            d=np.roll(near,sign,axis)
            samp=np.roll(color,sign,axis)
            sel=d&~nxt
            color[sel]=samp[sel];nxt|=d
        near=nxt
    return near,color

def elevations(keys,z):
    for a,b in zip(keys,keys[1:]):
        if min(a[0],b[0])-.01<=z<=max(a[0],b[0])+.01:
            t=(z-a[0])/(b[0]-a[0] or .01)
            yield tuple(u+(v-u)*t for u,v in zip(a[1:],b[1:]))
            return

def column(features,x,unit):
    solid=[];best=1.e6;best_fit=None
    for name,(cx,cy,rx,ry) in features:
        dx=abs(x-cx)
        error=dx-rx
        if error<best:best=error;best_fit=(name,cy)
        if error>unit*.36:continue
        span=max(.47*unit,ry*max(0,1-(dx/max(.2,rx))**2.32)**.463)
        lo=int(round((cy-span+.33*unit)/unit))
        hi=int(round((cy+span-.33*unit)/unit))
        solid.append((lo,hi,name))
    if not solid and best_fit:
        name,cy=best_fit
        v=round(cy/unit)
        solid=[(v,v,name)]
    return solid

def sculpt(front,rear,side,info,opaque=False):
    N=info['grid'];origin=N//2
    floor=info['floor'];unit=info['unit']
    cx,bx,sy=info['center'];cut=info['range_']
    axis=np.arange(N,dtype=np.int32)-origin
    rows=floor-(np.arange(N)+.46)*unit
    layer=np.logical_and(rows>=cut[0],rows<=cut[1])
    fx,fc=scan(front,cx+axis*unit,rows,unit,opaque)
    fx[~layer,:]=False
    chin=info['chin']
    maps=info.get('neckmap',[chin,chin])
    def rowmap(z):
        return np.interp(rows,[info['top'],chin,floor],[info['top'],z,floor])
    if rear is not None:
        rx,rc=scan(rear,bx-axis*unit,rowmap(maps[0]),unit,opaque)
    else:
        rx,rc=fx.copy(),fc.copy()
    if side is not None:
        sx,sc=scan(side,sy+axis*unit,rowmap(maps[1]),unit,opaque)
    else:sx=sc=None
    limit=info.get('bounds')
    if limit:
        fx[:,(axis*unit<limit[0])|(axis*unit>limit[1])]=False
        rx[:,(axis*unit<limit[0])|(axis*unit>limit[1])]=False
    rx[~layer,:]=False
    if sx is not None:
        sx[~layer,:]=False
    # The skull, coat, sleeves and props each occupy an independent 3D volume.
    labels=['','body','footL','footR','trail','armL','armR','head']
    ids={n:j for j,n in enumerate(labels)}
    field=np.zeros((N,N,N),np.uint8)
    for z,drawing_y in enumerate(rows):
        if not layer[z]:continue
        feats=[(k,v)for k,seq in info['rails']for v in elevations(seq,drawing_y)]
        if not feats:
            for offset in (unit*.55,-unit*.55,unit,-unit):
                feats=[(k,v)for k,seq in info['rails']for v in elevations(seq,drawing_y+offset)]
                if feats:break
        if not feats:continue
        for xi in np.flatnonzero(fx[z]):
            x=axis[xi]*unit
            solid=column(feats,x,unit)
            for a,b,k in solid:
                lo=max(1,a+origin);hi=min(N-2,b+origin)
                if lo>hi:continue
                layer1=field[z,xi,lo:hi+1]
                layer1[:]=np.maximum(layer1,ids[k])
    if not field.any():raise ValueError('没有识别到封闭的角色轮廓，请检查正视图与底色')
    # Preserve the inside of the long rear drape where the feet diverge.
    if rear is not None:
        for z,py in enumerate(rows):
            if not layer[z] or py<=info['waist']:continue
            tails=[(p,v) for p,seq in info['rails'] if p=='trail' for v in elevations(seq,py)]
            if not tails:continue
            for x in np.flatnonzero(rx[z]&~fx[z]):
                for name,(cx1,cy,r,h) in tails:
                    if abs(axis[x]*unit-cx1)>r:continue
                    y=origin+round(cy/unit)
                    if 2<=y<N-2:field[z,x,y-1:y+1]=ids[name]
    if sx is not None:
        keep,_=close_shape(sx,sc,1)
        # Trim broad overhangs while preserving a complete fore view.
        ok=(keep[:,None,:]&(field>0)).any(axis=2)
        field[~keep[:,None,:]&ok[:,:,None]]=0
    # Close seams where two tapered sections meet. The connection runs through
    # the shorter depth interval and only across occupied neighbouring columns.
    if info.get('bridge',True):
        for ax in (0,1):
            occ=field>0
            beg=occ.argmax(2);end=N-1-occ[:,:,::-1].argmax(2)
            occ1=occ.any(2)
            ngh=np.roll(end,1,axis=ax)
            mask=occ1&np.roll(occ1,1,axis=ax)&(beg>ngh+1)&(beg-ngh<=5)
            for z1,x1 in np.argwhere(mask):
                lo=ngh[z1,x1];hi=beg[z1,x1]
                field[z1,x1,lo+1:hi]=field[z1,x1,hi]
            ngh=np.roll(beg,1,axis=ax)
            mask=occ1&np.roll(occ1,1,axis=ax)&(end<ngh-1)&(ngh-end<=5)
            for z1,x1 in np.argwhere(mask):
                lo=end[z1,x1];hi=ngh[z1,x1]
                field[z1,x1,lo+1:hi]=field[z1,x1,lo]
        around=sum(np.roll((field>0).astype(np.int8),s,axis=a) for a in range(3)for s in (-1,1))
        lonely=(field>0)&(around==0)
        field[lonely]=0
    if info.get('regular',True):
        # Joint-aware clean-up for cropped specks and camera-space slivers.
        # Remove very small isolated islands from the solid, before meshing.
        field=trim(field,info.get('islands',max(4,N//6)))
    # Keep core surfaces available to rotate each limb independently.
    edge=np.zeros_like(field,dtype=bool)
    for axis_id in range(3):
        for j in (-1,1):
            edge|=(field!=np.roll(field,j,axis=axis_id))
    z,x,y=np.where(edge&(field>0))
    active=(field!=0)
    first=active.argmax(2)[z,x];last=N-1-active[:,:,::-1].argmax(2)[z,x]
    left=active.argmax(1)[z,y];right=N-1-active[:,::-1,:].argmax(1)[z,y]
    # Material assignment depends only on the geometry, never on camera angle.
    backok,backrgb=close_shape(rx,rc,2)
    frontok,frontrgb=close_shape(fx,fc,2)
    F=frontrgb[z,x];B=backrgb[z,x]
    D=(y-first);G=(last-y);H=np.minimum(x-left,right-x)
    ff=frontok[z,x];bb=backok[z,x]
    B=np.where(bb[:,None],B,F)
    F=np.where(ff[:,None],F,B)
    if rear is None:
        # Hide facial features from behind on an untextured back.
        hair=rows[z]<chin
        mid=np.mean(F[hair],axis=0) if hair.any() else np.array([115,85,118])
        B[hair]=mid*.81
    if sx is not None:
        sideok,sidergb=close_shape(sx,sc,2)
        S=sidergb[z,y]
        valid=sideok[z,y]
    else:
        S=F;valid=np.zeros_like(D,dtype=bool)
    # Side planes are concentrated near the lateral tangent. The front and
    # back stay crisp; no flat proxy planes or view-dependent texture swaps.
    use_side=valid&(((H==0)&(D>0)&(G>0))|((H==1)&(np.minimum(D,G)>=3)))
    color=np.where((D<=G)[:,None],F,B)
    color=np.where(use_side[:,None],S,color)
    if sx is not None:
        # Reconcile borders where thin locks are visible to two projections.
        strip=valid&(H==0)
        contour=strip&((D==0)|(G==0))
        center_face=contour&(rows[z]<chin)&(rows[z]>chin-55)&(np.abs(x-origin)<30/unit)&(D<=1)
        side_core=strip&~center_face&((D+G)>1)
        side_core=valid&(H==0)
        # Do not stretch a keyline across a long span of side-facing cells.
        sidewall=valid&(H<=2)&(np.minimum(D,G)>1)
        color=np.where(sidewall[:,None],S,color)
        dim_side=(~valid)&(H<2)&(np.minimum(D,G)>0)
        color=np.where(dim_side[:,None],.77*color+.23*np.array((94.,60.,82.)),color)
        # A projected front or rear contour is an actual contour only on its
        # respective tangent; treat outer pixels as a single consistent line.
        r0=(active.any(2))
        rim=(np.roll(r0,1,0)&np.roll(r0,-1,0)&np.roll(r0,1,1)&np.roll(r0,-1,1))
        profile=active.any(1)
        inner=(np.roll(profile,1,0)&np.roll(profile,-1,0)&np.roll(profile,1,1)&np.roll(profile,-1,1))
        corner=(~rim[z,x])&((D==0)|(G==0))&(~inner[z,y])
        color[corner]=np.minimum(color[corner],np.array([83,51,67]))
    if 'palette' in info:
        color=palette_color(color,info['palette'])
    color=np.clip(np.rint(color),0,255).astype(np.uint8)
    parts={k:{} for k in labels[1:]}
    rgba=np.column_stack((x-origin,y-origin,z,field[z,x,y],color))
    for xx,yy,zz,seg,r,g,b in rgba.tolist():
        parts[labels[seg]][(xx,yy,zz)]='%02x%02x%02x'%(r,g,b)
    if sx is not None:
        extra={}
        X=side_core & ((D==0)|(G==0)|(D==1)|(G==1))
        sided=S[X]
        if 'palette' in info:sided=palette_color(sided,info['palette'])
        for a,b,c,r,g,b1 in np.column_stack((x[X]-origin,y[X]-origin,z[X],sided.astype(np.int32))).tolist():
            extra[(a,b,c)]='%02x%02x%02x'%(r,g,b1)
        info['tangent']=extra
    return parts

def palette_color(samples,palette):
    keys=np.array([list(bytes.fromhex(s))for s in palette],np.float32)
    c=samples.astype(np.float32)
    # Slightly emphasize chroma to separate ribbons and gem accents.
    Y=np.mean(c,axis=1,keepdims=True)
    c=(Y-151)*1.075+151+1.15*(c-Y)
    out=np.empty_like(c)
    for j in range(0,len(c),768):
        block=c[j:j+768]
        dist=(block[:,None,:]-keys[None,:,:])
        err=np.sum(dist*dist,axis=2)
        out[j:j+768]=keys[err.argmin(1)]
    return out

def trim(field,count):
    # Label 26-connected components. Resolve sparse objects row by row by
    # joining runs on four neighbouring scan lines.
    nz=np.pad(field!=0,((0,0),(0,0),(1,1)))
    changes=np.diff(nz.astype(np.int8),axis=2)
    z,x,left=np.where(changes==1);right=np.where(changes==-1)[2]-1
    parent=list(range(len(x)));totals=[0]*len(parent)
    def find(k):
        while parent[k]!=k:
            parent[k]=parent[parent[k]]
            k=parent[k]
        return k
    runs=defaultdict(list)
    for index,(zz,xx,lo,hi) in enumerate(zip(z.tolist(),x.tolist(),left.tolist(),right.tolist())):
        for a,b in ((-1,-1),(-1,0),(-1,1),(0,-1)):
            for j in runs.get((zz+a,xx+b),()):
                if right[j]>=lo-1 and left[j]<=hi+1:parent[find(j)]=find(index)
        runs[zz,xx].append(index)
    for j in range(len(x)):totals[find(j)]+=int(right[j]-left[j]+1)
    for j in range(len(x)):
        if totals[find(j)]<count:field[z[j],x[j],left[j]:right[j]+1]=0
    return field
