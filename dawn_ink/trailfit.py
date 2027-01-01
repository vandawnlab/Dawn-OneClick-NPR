# SPDX-License-Identifier: GPL-3.0-or-later
"""Fit a trailing appendage using the rest mesh and the palette in the AI sheet.
No color is invented. The replacement is a rigid shell, not another screen chart.
"""
import numpy as np
from . import aiatlas,aivolume
EMPTY=255

def spine(v):
    """Only accept narrow, long, descending geometry behind the hips."""
    if v is None or len(v)<32:return None
    x,y,z=np.asarray(v).T
    if not np.all(np.isfinite(v)):return None
    lo,hi=np.quantile(z,[.005,.995])
    if not (-.025<=lo<.16 and .44<hi<.84 and hi-lo>.32):return None
    if np.quantile(np.abs(x),.97)>.092 or np.median(y)<.13 or np.quantile(y,.94)<.24:return None
    if np.quantile(y,.03)<-.05 or np.ptp(y)<.18:return None
    # Work from the tip towards the pelvis. A centred, trailing appendage
    # should change sides as the orthographic camera passes the front.
    levels=np.linspace(lo,hi,18)
    values=[]
    for t in levels:
        near=np.abs(z-t)<(hi-lo)/23.
        if np.count_nonzero(near)<3:continue
        px,py=x[near],y[near]
        values.append((t,float(np.median(px)),float(np.median(py)),float(np.ptp(px)),float(np.ptp(py))))
    if len(values)<10:return None
    curve=np.array(values)
    if curve[:4,2].mean()-curve[-3:,2].mean()<.126:return None
    if np.any(np.abs(np.diff(curve[:,2]))>.14):return None
    return curve

def branch(index,sign,cap):
    """Trace a long outer strip from the feet up to its first attachment."""
    h,n=index.shape;mid=n//2
    grid=mid+sign*np.arange(mid)
    occ=index[:,grid]!=EMPTY
    rows=[]
    for z in range(cap+1):
        runs=np.where(np.diff(np.r_[0,occ[z],0]))[0].reshape(-1,2)
        if len(runs)<2:continue
        end=runs[-1,1]-1
        if end<.097*n:continue
        for i in range(1,len(runs)):
            point=runs[i,0];body=runs[i-1,1]-1
            if point<.076*n or end-point+1>.171*n or body<max(1,int(.022*n)):continue
            # Do not confuse the two halves of a boot or a tiny hem gap
            # with a long appendage.
            if not np.any(occ[z,:int(.105*n)]):continue
            if rows and z-rows[-1][0]>max(2,h*.046):break
            rows.append((z,int(body),int(point),int(end)))
            break
    if not rows or rows[0][0]>.053*h:return None
    last=rows[-1][0]
    if len(rows)<max(4,int(h*.076)) or len(rows)<.61*(last+1):return None
    sample=np.array(rows)
    if np.median(sample[:,3])<.122*n or np.median(sample[:,2]-sample[:,1])<1.9:return None
    if np.ptp(sample[:,3])>.224*n:return None
    gate=np.zeros_like(index,dtype=bool)
    start=np.interp(np.arange(last+1),sample[:,0],sample[:,2])
    for z,p in enumerate(start):
        pos=max(1,int(round(p)))
        gate[z,grid[pos:]]=occ[z,pos:]
    # Beyond the first contact, follow only the part still outside the torso.
    # Its colour is available to the new shell even close to the attachment.
    limit=int(round(np.median(sample[-min(len(rows),3):,1])))+1
    limit=max(limit,int(.075*n))
    stop=min(cap+1,last+max(3,int(.105*h))+1)
    for z in range(last+1,stop):
        tail=np.flatnonzero(occ[z])
        if not len(tail) or tail[-1]<=limit+1:break
        if z-last>1 and tail[-1]>np.max(sample[-3:,3])+2:break
        gate[z,grid[limit+1:]]=occ[z,limit+1:]
    if np.count_nonzero(gate)<max(8,.004*n*n):return None
    return gate,rows

def split(key,maps,colors):
    n,_,h,_=aiatlas.SIZES[key]
    cap=int(h*{'PUFF':.275,'CAMPUS':.374,'DETAIL':.408}[key])
    tracks=[];sources=[]
    for i,index in enumerate(maps):
        candidates=[]
        for sign in (-1,1):
            reg=branch(index,sign,cap)
            if reg is not None:
                mask,rows=reg
                candidates.append((int(mask.sum()),len(rows),sign,mask,rows))
        if not candidates:return None
        candidates.sort(key=lambda r:r[:2],reverse=True)
        if len(candidates)>1 and candidates[1][0]>candidates[0][0]*.59:return None
        area,_,sign,mask,rows=candidates[0]
        tracks.append((sign,mask,rows))
        sources.append(np.bincount(index[mask],minlength=len(colors)).astype(float)/area)
    # Register only if observations disagree with projection and the separate
    # appendages have a common palette. Leave already-correct sheets alone.
    if all(tracks[i][0]==sign for i,sign in [(1,-1),(2,-1),(4,1),(5,1)]):return None
    average=np.mean(sources,axis=0)
    if min(float(np.sum(np.sqrt(s*average)))for s in sources)<.37:return None
    out=maps.copy()
    for i,(sign,mask,rows) in enumerate(tracks):
        out[i][mask]=EMPTY
        # Retain the ink at cut edges of touching regions using the nearest
        # dark observation on this same silhouette.
        z0=rows[-1][0]+1
        for z in np.flatnonzero(mask.any(1)):
            if z<z0:continue
            line=np.flatnonzero(out[i,z]!=EMPTY)
            if len(line)<2:return None
            hit=line[-1] if sign==1 else line[0]
            palette=maps[i,z,mask[z]]
            edge=palette[np.argmin(np.sum(colors[palette].astype(float),axis=1))]
            if np.sum(colors[edge].astype(float))<np.sum(colors[out[i,z,hit]].astype(float)):
                out[i,z,hit]=edge
    return out,tracks

def joint(tracks,meta):
    height=meta['pivots']['body'][2]
    root=max(height+1,round(np.median([np.flatnonzero(g.any(1)).max()for _,g,_ in tracks])))
    return min(root,meta['pivots']['head'][2]-2)

def sampled(data,tracks,surface,meta):
    """Resample actual tagged triangles at the reference's hip and shoe levels."""
    curve,xyz,srgb=surface
    n=meta['grid'];root=joint(tracks,meta)
    if root<5 or len(xyz)<80:return None
    valid=(np.isfinite(xyz)&np.isfinite(srgb)).all(1)
    if valid.sum()<.98*len(xyz):return None
    v=xyz[valid].copy();colors=np.clip(srgb[valid],0.,1.)*255
    # Keep fins separated in profile, including on the shortest grid.
    start,end=curve[[0,-1],0]
    v[:,2]=np.clip((v[:,2]-start)/(end-start),0.,1.)*root
    v[:,1]*=n*min(.95,.405/max(.05,np.quantile(v[:,1],.997)))
    v[:,0]*=n*1.27
    x,y,z=np.rint(v).astype(np.int32).T
    use=(y>=1)&(x*x+y*y<(n//2-2)**2)
    if use.sum()<.91*len(x):return None
    cells,ids,cnt=np.unique(z[use]*n*n+y[use]*n+x[use]+n//2,return_counts=True,return_inverse=True)
    ids=ids.ravel();colors=colors[use]
    z=cells//(n*n);y=(cells//n)%n;x=cells%n-n//2
    if len(np.unique(z))<root+1:return None
    def mean(c):return np.column_stack([np.bincount(ids,w)/cnt for w in c.T])
    # Keep contrasting, repeated inlays. Do not average a thin gold or silver
    # band into a dark muddy texel on a downsampled cross-section.
    chroma=colors-colors.mean(1,keepdims=True)
    base=np.median(chroma,axis=0)
    contrast=np.linalg.norm(chroma-base,axis=1)
    accent=(contrast>max(36.,np.median(contrast)*3.))&(colors.mean(1)>np.median(colors.mean(1)))
    ratio=np.bincount(ids,accent.astype(float))/cnt
    value=mean(colors)
    hi=(ratio>.26)&(cnt>=2)
    value[hi]=mean(colors*accent[:,None])[hi]/ratio[hi,None]
    pal=data[1].astype(float)
    dist=value[:,None]-pal[None]
    score=(dist**2).sum(2)+2.*dist.var(2)
    code=score.argmin(1)
    shell={(int(a),int(b),int(c)):int(j) for a,b,c,j in zip(x,y,z,code)}
    # Close thin wall cavities across X only. Open spaces between the fins
    # along Y remain open even when the original drawing filled them.
    spans={}
    for (a,b,c),j in shell.items():spans.setdefault((b,c),[]).append(a)
    for (b,c),k in spans.items():
        if max(k)-min(k)>.105*n:continue
        for a in range(min(k)+1,max(k)):
            if (a,b,c) not in shell:shell[a,b,c]=shell[min(k,key=lambda p:abs(p-a)),b,c]
    # A detached component signals a partial texture or a second object.
    seed=min((p for p in shell if p[2]==root),key=lambda p:p[1]+abs(p[0]))
    fringe=[seed];seen={seed}
    while fringe:
        a,b,c=fringe.pop()
        for i in (a-1,a,a+1):
            for j in (b-1,b,b+1):
                for k in (c-1,c,c+1):
                    q=(i,j,k)
                    if q in shell and q not in seen:seen.add(q);fringe.append(q)
    if len(seen)<len(shell)*.96 or min(p[2] for p in seen)>0 or seed[1]>n*.095:return None
    return {p:v for p,v in shell.items() if p in seen}

def tail(data,tracks,curve,meta):
    """Fallback for a measured centreline without reliable UV coverage."""
    maps,pal=data;n=meta['grid']
    tip=curve[0,0];base=curve[-1,0]
    root=joint(tracks,meta)
    if root<5:return None
    t=np.linspace(tip,base,root+1)
    x,y,wx,wy=[np.interp(t,curve[:,0],curve[:,i])for i in (1,2,3,4)]
    # Preserve the direction and local curvature while fitting the small grid.
    factor=min(.98,.403/max(.001,y.max()))
    x=x*n*factor;y=y*n*factor
    y[-1]=min(y[-1],max(1.,n*.017))
    z=np.arange(root+1);profile=z/root
    width=np.clip(wx*n*.58+np.sqrt(np.maximum(wy,0.))*n*.064,.012*n,.052*n)
    width=np.maximum(width,n*(.021+.013*np.sin(profile*np.pi)))
    width[:max(1,round(root*.14))]*=.68
    def smooth(v):return np.convolve(np.pad(v,(1,1),mode='edge'),[.21,.58,.21],'valid')
    x=smooth(x);y=smooth(y);width=smooth(width)
    width[0]=min(width[0],.87)
    allcolors=[]
    for i,(_,mask,_) in enumerate(tracks):
        allcolors.extend(maps[i][mask].tolist())
    colors=pal.astype(float)
    light=colors@np.array([.27,.62,.11])
    ids=np.array(allcolors)
    dark=ids[light[ids].argmin()]
    if np.quantile(light[ids],.89)-light[dark]<18:return None
    # Infer the dominant fabric or scale colour and its light and dark ramps.
    # Rare skin and hem samples along a join must not turn into tail stripes.
    freq=np.bincount(ids,minlength=len(pal))
    chroma=colors-light[:,None]
    anchor=np.argmax(freq*np.clip(np.ptp(colors,axis=1)*.026,.24,1.2))
    diff=np.linalg.norm(chroma-chroma[anchor],axis=1)
    ramp=(freq>0)&(diff<max(17.,np.linalg.norm(chroma[anchor])*.84))
    entries=ids[ramp[ids]]
    if len(entries)<max(8,len(ids)*.21):entries=ids
    def ramp_color(level):
        value=np.quantile(light[entries],level)
        return int(entries[np.argmin(np.abs(light[entries]-value))])
    darkmid=ramp_color(.14);main=ramp_color(.65);lit=ramp_color(.96)
    # Quantiles preserve short highlights without camera noise.
    accent=(diff>35)&(light>light[anchor]+13)&(np.ptp(colors,axis=1)>30)&(freq>1)
    trim=int(np.argmax(np.where(accent,freq*light,0)))if np.any(accent)else lit
    shell={};diameter=n//2-2
    for i in range(root+1):
        center=x[i];cx=y[i];r=max(.72,width[i])
        # Close successive centreline sections in Y to avoid floating beads.
        lo=(cx+y[min(root,i+1)])*.5
        hi=(cx+y[max(0,i-1)])*.5
        low,high=min(lo,hi,cx),max(lo,hi,cx)
        # Give the curved underside a shade, the ridge its highlight.
        # Contrast texels, if present in the source, define small scale fins.
        tip=(i==max(1,round(root*.18)) or i==max(2,round(root*.34)))
        for b in range(round(low-r),round(high+r)+1):
            for a in range(round(center-r),round(center+r)+1):
                dist=np.hypot(a-center,b-np.clip(b,low,high))
                if dist>r+.21 or b<1 or a*a+b*b>=diameter*diameter:continue
                v=lit if b>cx+.34 else (main if b>cx-.6 else darkmid)
                if tip and b>cx+.36:v=trim
                shell[(a,b,i)]=v
    if len(shell)<root*2:return None
    return shell

def build(key,data,curve):
    if curve is None:return aivolume.build(key,data)
    split_result=split(key,*data)
    if split_result is None:return aivolume.build(key,data)
    body,tracks=split_result
    try:
        pkg=aivolume.build(key,(body,data[1]))
    except ValueError:
        return aivolume.build(key,data)
    meta,parts,palette,ix=pkg
    shape=None
    if isinstance(curve,tuple):
        shape=sampled(data,tracks,curve,meta)
        curve=curve[0]
    if not shape:shape=tail(data,tracks,curve,meta)
    if not shape:return aivolume.build(key,data)
    # The visual hull can include a loose band of cells that are invisible
    # in profile. At a true 3D joint those cells must belong to the tail,
    # otherwise a gap opens up as the body chart fades at a grazing angle.
    root=max(p[2]for p in shape)
    band=max(2,round(root*.115))
    hub={p for p in shape if p[2]>=root-band and p[1]>=meta['grid']*.043}
    avoid=set()
    for label,(xyz,tex) in list(parts.items()):
        points=list(map(tuple,xyz.astype(int)))
        remain=np.asarray([p not in hub for p in points])
        if not remain.any():return aivolume.build(key,data)
        if not remain.all():
            parts[label]=xyz[remain],tex[:,remain]
            meta['directional'][label]=meta['directional'][label][:,remain]
            meta['facets'][label]=meta['facets'][label][remain]
        avoid.update(p for p,keep in zip(points,remain)if keep)
    keep=[p for p in shape if p not in avoid]
    if len(keep)<max(4,meta['grid']*.45):return aivolume.build(key,data)
    pts=np.asarray(keep,dtype=np.float32);ids=np.array([shape[p] for p in keep],np.uint32)
    extra=np.full((6,len(pts)),EMPTY,np.uint8)
    if 'trail' in parts:
        old,tab=parts['trail']
        pts=np.concatenate([old,pts]);cols=np.concatenate([tab,ids[None]],axis=1)
        extra=np.column_stack((meta['directional']['trail'],extra))
        facet=np.concatenate([meta['facets']['trail'],ids.astype(np.int16)])
    else:
        cols=ids[None];facet=ids.astype(np.int16)
    parts['trail']=pts,cols
    meta['directional']['trail']=extra
    meta['facets']['trail']=facet
    meta['rigid_tail']=len(keep)
    return pkg
