# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi-view voxel reconstruction from automatically registered turnarounds."""
import numpy as np
from . import aiatlas as at, aiplan as plan
EMPTY=255

def distance(sheet):
    # Truncated image distance to the nearest occupied observation. A tolerance
    # lets distinct views disagree by a few pixels along loose hair or a hem.
    v=sheet!=EMPTY
    d=np.where(v,0.,13.).astype(np.float32)
    for k in range(1,13):
        p=np.pad(v,((0,0),(1,1),(1,1)))
        live=(p[:,:-2,1:-1]|p[:,2:,1:-1]|p[:,1:-1,:-2]|p[:,1:-1,2:])
        if k%3:
            live|=p[:,:-2,:-2]|p[:,2:,2:]|p[:,:-2,2:]|p[:,2:,:-2]
        d[live&~v]=k;v|=live
    return d

def field(cells):
    d=np.pad(cells.astype(np.int8),1)
    return (d[2:,1:-1,1:-1]+d[:-2,1:-1,1:-1]+d[1:-1,2:,1:-1]+d[1:-1,:-2,1:-1]+
            d[1:-1,1:-1,2:]+d[1:-1,1:-1,:-2])

def connected(solid,threshold=.006):
    # Fast 26-connected components from spans, without scipy in Blender.
    h,w,d=solid.shape
    diffs=np.diff(np.pad(solid.astype(np.int8),((0,0),(0,0),(1,1))),axis=2)
    z,y,x=np.where(diffs==1);end=np.where(diffs==-1)[2]
    label=z*w+y
    bins=np.r_[0,np.cumsum(np.bincount(label,minlength=h*w))]
    parent=list(range(len(x)))
    def find(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]];i=parent[i]
        return i
    for i,(a,b,u,v) in enumerate(zip(z.tolist(),y.tolist(),x.tolist(),end.tolist())):
        for r in (a*w+b-1,(a-1)*w+b-1,(a-1)*w+b,(a-1)*w+b+1):
            if r<0:continue
            for j in range(bins[r],bins[r+1]):
                if x[j]>v:break
                if end[j]>=u:
                    p,q=find(i),find(j)
                    if p!=q:parent[max(p,q)]=min(p,q)
    if len(x)==0:return 0
    ids=np.array([find(k) for k in range(len(x))])
    mass=np.bincount(ids,weights=(end-x))
    small=mass[ids]<max(3,mass.max()*threshold)
    for i in np.flatnonzero(small):solid[z[i],y[i],x[i]:end[i]]=False
    return int(small.sum())

def shell(solid):
    # The first sample along a diagonal ray may be surrounded by all six
    # face neighbours. Keep such diagonal surface cells as well. This gives
    # both obliques a continuous silhouette without painting over real gaps.
    skin=field(solid)<6
    p=np.pad(solid,((0,0),(1,1),(1,1)))
    skin|=~(p[:,:-2,:-2]&p[:,:-2,2:]&p[:,2:,:-2]&p[:,2:,2:])
    return solid&skin

def positions(n):
    gy,gx=np.indices((n,n),dtype=np.int16)-n//2
    angles=np.deg2rad(np.array(plan.SIX))[:,None,None]
    xp=np.rint(gx*np.cos(angles)-gy*np.sin(angles)).astype(np.int16)+n//2
    radius=np.hypot(gx,gy).astype(np.float32)
    return gx,gy,radius,np.clip(xp,0,n-1)

def form(maps,n):
    channels,h,_=maps.shape
    X,Y,R,rays=positions(n)
    fielddist=distance(maps)
    xyz=np.zeros((h,n,n),bool)
    ok=R<(n*.5-1.35)
    weight=n*.014
    for z in range(h):
        f,a,s,b,l,c=[fielddist[i,z,rays[i]] for i in range(6)]
        direct=np.minimum(f,b)
        side=np.minimum(s,l)
        loss=.72*(f**2+b**2)+.94*(s**2+l**2)+1.25*(a**2+c**2)
        loss+=(R/n)**2*2.4
        loss[~ok]=1.e7
        agree=(direct==0).astype(np.int8)+(side==0)+(a==0)+(c==0)
        available=ok&((agree==4)|((agree>=3)&(loss<=6.2*weight**2+1.3))|
                       ((agree==2)&(loss<3.25*weight**2)))
        # Put missing silhouette rays on the least conflicting physical cell,
        # preferring places already supported by adjoining cross-sections.
        soft=loss+np.where(available,-7.,0.)+np.where(xyz[max(0,z-1)],-3.,0.)
        flat=soft.ravel()
        for i in (0,3,2,4,1,5):
            row=maps[i,z]!=EMPTY
            if not row.any():continue
            where=rays[i]
            missing=row.copy()
            missing[where[available]]=False
            missing[[0,-1]]=False
            if not missing.any():continue
            targets=np.flatnonzero(missing)
            cost=np.full(n,1.e8,np.float32)
            pix=where.ravel()
            np.minimum.at(cost,pix,flat)
            best=np.full(n,len(flat),np.int32)
            take=np.flatnonzero(flat<=cost[pix]+.00001)
            np.minimum.at(best,pix[take],take)
            keep=targets[cost[targets]<1.e6]
            available.ravel()[best[keep]]=True
        xyz[z]=available
    # Close sub-voxel cracks without bridging open space between the ankles.
    for i in range(2):
        k=field(xyz)
        close=k>=4
        if i==0:
            for ax in (0,1,2):
                p=np.roll(xyz,1,axis=ax)&np.roll(xyz,-1,axis=ax)
                if not ax:p[[0,-1]]=False
                close|=p&(k>=3)
        xyz|=close&ok
    unfiltered=xyz.copy()
    if connected(xyz,.0021):
        # A tiny floating sliver in the fitted volume can still represent
        # the continuous edge of a cuff in an input. Rehouse such rays on
        # neighbouring cells of the main mesh. Never re-add a loose cluster.
        removed=unfiltered&~xyz
        zr,yr,xr=np.where(removed)
        for i in (0,3,2,4,1,5):
            lost=np.zeros((h,n),bool)
            lost[zr,rays[i,yr,xr]]=True
            lost&=maps[i]!=EMPTY
            if not lost.any():continue
            z,y,x=np.where(xyz)
            lost[z,rays[i,y,x]]=False
            target=maps[i]!=EMPTY
            pad=np.pad(target.astype(np.int8),1)
            near=sum(pad[j:j+h,k:k+n] for j in range(3)for k in range(3))
            supported=np.pad((near>=3)&target,1)
            tip=(near==2)&np.logical_or.reduce([supported[j:j+h,k:k+n] for j in range(3)for k in range(3)])
            lost&=(near>=3)|tip
            if np.count_nonzero(lost)>4*n:continue
            # Work down from the cuff. Only extend the 26-connected main
            # component, with a strict bound on displacement from the fit.
            for z,u in reversed(list(zip(*np.where(lost)))):
                ys,xs=np.where(ok&(rays[i]==u))
                touch=np.zeros(len(xs),bool)
                for dy in (-1,0,1):
                    for dx in (-1,0,1):
                        touch|=xyz[max(0,z-1):z+2,ys+dy,xs+dx].any(0)
                attached=np.flatnonzero(touch)
                if not len(attached):continue
                ys=ys[attached];xs=xs[attached]
                prev=np.flatnonzero((zr==z)&(rays[i,yr,xr]==u))
                dist=((ys[:,None]-yr[prev])**2+(xs[:,None]-xr[prev])**2).min(1)
                if dist.min()>4.:continue
                best=np.argmin(dist)
                xyz[z,ys[best],xs[best]]=True
    if xyz.sum()<48:raise ValueError('图集没有足够的立体轮廓信息')
    return xyz,rays

def anchors(solid,key):
    h,n=solid.shape[0],solid.shape[1]
    ratio={'CAMPUS':.566,'PUFF':.331,'DETAIL':.644}[key]
    base=round(h*ratio)
    levels=np.arange(max(4,base-round(h*.078)),min(h-2,base+round(h*.07)+1))
    widths=np.count_nonzero(solid.any(axis=1),axis=1)
    density=np.sqrt(solid.sum((1,2)))
    score=widths[levels]+density[levels]*.72+np.abs(levels-base)*.95
    neck=int(levels[score.argmin()])+1
    waist=int(round(neck*(.49 if key=='PUFF' else .56)))
    sh=max(waist+1,neck-int(round(.046*h)))
    reach=max(2,round(n*(.094 if key=='PUFF' else .077)))
    shoe=max(2,round(n*.047))
    piv={'head':[0,0,neck],'body':[0,0,waist],'trail':[0,4,waist]}
    for sign,k in ((-1,'L'),(1,'R')):
        piv['arm'+k]=[sign*reach,0,sh]
        piv['foot'+k]=[sign*shoe,0,waist]
    return piv

def build(kind,data):
    maps,pal=data
    n,bottom,h,_=at.SIZES[kind]
    solid,rays=form(maps,n)
    piv=anchors(solid,kind)
    waist=piv['body'][2];neck=piv['head'][2];sh=piv['armR'][0]
    gz,gy,gx=np.where(solid)
    x=gx-n//2;y=gy-n//2
    parts=np.zeros(len(gx),np.uint8)
    parts[gz>=neck]=1
    arm=(np.abs(x)>=sh)&(gz<neck)&(gz>=waist-1)&(y<n*.071)
    parts[arm&(x<0)]=2;parts[arm&(x>=0)]=3
    feet=(gz<waist)&(abs(x)<max(3,n*.118))&(y<n*.095)&(parts==0)
    parts[feet&(x<0)]=4;parts[feet&(x>=0)]=5
    parts[(parts==0)&(gz<neck-1)&(y>=max(3,n*.064))&(gz<=waist+2)]=6
    # Store the real shells of each rigid piece. Generate a texture lookup for
    # every cell for each view, so depth, visibility and pose remain spatial.
    pieces=('body','head','armL','armR','footL','footR','trail')
    meta={'kind':kind,'grid':n,'bottom':bottom,'pivots':piv,'ink':False,
          'facets':{},'directional':{}}
    arrays={}
    for k,label in enumerate(pieces):
        sub=parts==k
        if not sub.any():continue
        inside=np.zeros_like(solid)
        inside[gz[sub],gy[sub],gx[sub]]=True
        Z,Y,X=np.where(shell(inside))
        uv=np.stack([maps[i,Z,rays[i,Y,X]] for i in range(6)])
        valid=(uv!=EMPTY).any(axis=0)
        if not valid.any():continue
        Z=Z[valid];Y=Y[valid];X=X[valid];uv=uv[:,valid]
        pts=np.column_stack((X-n//2,Y-n//2,Z)).astype(np.float32)
        # The static Blender mesh also receives a color per physical face.
        # Use the outermost orientation first, then a different known view.
        xx=pts[:,0];yy=pts[:,1]
        cam=np.deg2rad(np.array(plan.SIX))[:,None]
        rank=-np.sin(cam)*xx-np.cos(cam)*yy
        rank[uv==EMPTY]=-1.e5
        pick=uv[rank.argmax(0),np.arange(len(pts))]
        base=np.where(yy>0,uv[3],uv[0]);right=np.where(xx<0,uv[2],uv[4])
        base=np.where(base==EMPTY,pick,base);right=np.where(right==EMPTY,pick,right)
        # Provide a single coherent albedo in Workbench as well. The full
        # view-dependent color function lives on the material above it.
        front=(np.abs(xx)<np.maximum(1.,np.abs(yy)*1.72))
        base=np.where(front,base,right);right=base
        arrays[label]=(pts,base[None].astype(np.uint32))
        meta['directional'][label]=uv.copy()
        meta['facets'][label]=right.astype(np.int16)
    if 'head'not in arrays or 'body'not in arrays:raise ValueError('未能构成连续的身体和头部')
    rgba=np.column_stack((pal,np.full(len(pal),255,np.uint8)))
    edge=int(np.sum(pal.astype(float)**2,1).argmin())
    return meta,arrays,rgba,dict(line=edge,edge=edge)
