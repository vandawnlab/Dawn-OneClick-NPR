# SPDX-License-Identifier: GPL-3.0-or-later
"""UV-space extraction and transfer to a seam-wrapped crown. Uses only NumPy."""
import numpy as np

def raster(uv,points,h,w):
    """UV pixel centres linked to a barycentric 3D point, including mirrored charts."""
    p=uv.astype(np.float32)*np.array([w,h],np.float32)-.5
    lo=np.maximum(np.ceil(p.min(1)).astype(np.int32),0)
    hi=np.minimum(np.floor(p.max(1)).astype(np.int32)+1,[w,h])
    sizes=np.maximum(hi-lo,0)
    n=sizes[:,0]*sizes[:,1]
    steps=n.cumsum()
    if len(steps) and steps[-1]>96_000_000:raise ValueError('UV 重叠过多，请简化发片或拆分 UV')
    a=p[:,0];u=p[:,1]-a;v=p[:,2]-a
    det=u[:,0]*v[:,1]-u[:,1]*v[:,0]
    # Bound peak memory even for very large triangles.
    for start in range(0,int(steps[-1]) if len(n) else 0,160000):
        raw=np.arange(start,min(start+160000,steps[-1]),dtype=np.int32)
        idx=steps.searchsorted(raw,side='right')
        local=raw-(steps[idx]-n[idx])
        x=lo[idx,0]+local%sizes[idx,0]
        y=lo[idx,1]+local//sizes[idx,0]
        dx=x.astype(np.float32)-a[idx,0];dy=y.astype(np.float32)-a[idx,1]
        alpha=dx*v[idx,1]-dy*v[idx,0];beta=dy*u[idx,0]-dx*u[idx,1]
        with np.errstate(divide='ignore',invalid='ignore'):
            r=alpha/det[idx];s=beta/det[idx]
            good=(r>=-1e-6)&(s>=-1e-6)&(r+s<=1.000001)
        ii=idx[good];t=points[ii,0]
        loc=t+r[good,None]*(points[ii,1]-t)+s[good,None]*(points[ii,2]-t)
        yield y[good],x[good],loc

def sample(uv,points,h,w,low=.32,high=1.32):
    points=points.astype(np.float32)
    valid=(points[:,:,2].max(1)>=low)&(points[:,:,2].min(1)<=high)
    rows=[];total=0
    for y,x,q in raster(uv[valid],points[valid],h,w):
        ang=np.arctan2(q[:,0],q[:,1])
        radius=np.hypot(q[:,0],q[:,1])
        ok=(q[:,2]>low)&(q[:,2]<high)&(radius>.19)&(radius<1.16)
        total+=int(np.count_nonzero(ok))
        if total>6_000_000:raise ValueError('发片 UV 重叠过多，请先缩小引导图或分离发片')
        if ok.any():rows.append(np.stack((y[ok],x[ok],ang[ok],q[ok,2],radius[ok]),1).astype(np.float32))
    if not rows:return np.empty((5,0),np.float32)
    return np.concatenate(rows).T

WIDTH=2560
HEIGHT=768
FLOOR=-.125
SPAN=1.65

def luma(a):
    return a[...,0]*.2126+a[...,1]*.7152+a[...,2]*.0722
def linear(a):
    return np.where(a<=.04045,a/12.92,((a+.055)/1.055)**2.4)

def separate(pix,rows,custom=None,bias=0.,srgb=True,guard=None):
    """Recover just the coloured additive residue above neighbouring shaft colours.
    The threshold is measured in the crown, never in unrelated wardrobe islands.
    Return no data when a reliable band cannot be detected.
    """
    h,w=pix.shape[:2]
    iy,ix,angle,z,radius=rows
    y,x=iy.astype(np.int32),ix.astype(np.int32)
    raw=pix[y,x,:3].clip(0.,1.)
    if not srgb:raw=(np.maximum(raw,0.)**(1./2.2))
    good=(pix[y,x,3]>.52)&np.isfinite(raw).all(1)
    gate=good&(z>.55)&(z<1.185)&(abs(angle)<1.55)
    if np.count_nonzero(gate)<48:return None
    v=luma(raw)*255.
    base,peak=np.percentile(v[gate],[87.,99.39])
    diff=peak-base
    lift=max(.8,.111*diff)+bias
    shoulder=base+lift
    if custom is None:
        if diff<3.1 or diff>107. or base<24.:return None
        seed=gate&(v>=shoulder+diff*.29)&(v<=peak+max(2.2,.275*diff))
        if np.count_nonzero(seed)<15:return None
        # Use the strongest contiguous horizontal band, discarding the pale
        # halo, top gradient, string of beads and isolated white stars.
        hist=np.bincount((z[seed]*100).astype(int),minlength=150)
        box=np.convolve(hist,np.ones(17),'same')
        c=int(np.argmax(box))
        if box[c]<hist.sum()*.34 or c<56 or c>113:return None
        cluster=seed&(abs(z-c*.01)<.134)
        if not np.any(cluster):return None
        focus=float(np.median(z[cluster]))
        span=min(.198,max(.107,float(np.percentile(abs(z[cluster]-focus),99.8))*1.5+.03))
        if np.ptp(angle[cluster])<.06:return None
        candidates=good&(abs(z-focus)<span)&(v>shoulder-.36)&(v<=peak+max(2.2,.275*diff))
        if candidates.sum()>gate.sum()*.29:return None
        # Dots and stars often have a white centre with an antialiased border
        # in the same value range as the lock. Protect that border as well.
        white=(v>peak+max(2.2,.275*diff))&good
        if white.any():
            safe=np.zeros((h,w),bool)
            safe[y[white],x[white]]=True
            for axis in (0,1):
                for step in (1,2,4,6):
                    safe|=np.roll(safe,step,axis)|np.roll(safe,-step,axis)
            candidates&=~safe[y,x]
        core=good&(v>shoulder+diff*.36)&(v<=peak+max(2.2,.275*diff))&candidates
        if not core.any():return None
        support=np.zeros((h,w),bool)
        support[y[core],x[core]]=True
        for axis in (0,1):
            for step in (1,2):
                support|=np.roll(support,step,axis)|np.roll(support,-step,axis)
        candidates&=support[y,x]
    else:
        my=np.minimum((iy*custom.shape[0]/h).astype(int),custom.shape[0]-1)
        mx=np.minimum((ix*custom.shape[1]/w).astype(int),custom.shape[1]-1)
        guide=np.clip(custom[my,mx],0.,1.)
        candidates=good&(guide>.002)
        if not np.any(candidates):return None
        focus=float(np.median(z[candidates]))
        peak=np.percentile(v[candidates],90)
        span=.9
        base=min(base,peak-2.)
    idc=np.flatnonzero(candidates)
    if len(idc)<8:return None
    chosen=np.zeros((h,w),bool)
    chosen[y[idc],x[idc]]=True
    members=np.zeros((h,w),bool)
    members[y[good],x[good]]=True
    # Sample only pixels inside the same hair material. Reject ink and
    # discontinuous dark boundaries. The first valid stop wins in each ray.
    p,q=np.nonzero(chosen)
    if len(p)>1200000:raise ValueError('亮纹范围过大，请缩小引导遮罩')
    center=pix[p,q,:3].clip(0.,1.)
    if not srgb:center=center**(1./2.2)
    neighbour=np.zeros_like(center)
    total=np.zeros(len(p),np.float32)
    d_ref=max(5.,min(29.,peak-base))
    seen=np.zeros((h,w),bool)
    seen[p,q]=True
    for dx,dy in ((0,1),(0,-1),(1,0),(-1,0),(1,-1),(-1,-1),(-1,1),(1,1)):
        open_ids=np.arange(len(p))
        for r in (1,2,4,7,11,16,23,32,45,61,82,115,160):
            if len(open_ids)==0:break
            a=p[open_ids]+dy*r;b=q[open_ids]+dx*r
            inside=(a>=0)&(b>=0)&(a<h)&(b<w)
            a=a[inside];b=b[inside];open_ids=open_ids[inside]
            ok=members[a,b]
            probe=pix[a,b,:3].clip(0.,1.)
            if not srgb:probe=probe**(1./2.2)
            light=luma(probe)*255.
            match=ok&(~seen[a,b])&(light>base-max(7.,d_ref*.75))&(light<base+max(2.,lift+1))
            if custom is not None:
                match=ok&(~seen[a,b])&(light>np.maximum(0.,luma(center[open_ids])*255.-125.))
            if np.any(match):
                ids=open_ids[match]
                weight=1./(4.+r)
                neighbour[ids]+=probe[match]*weight
                total[ids]+=weight
            open_ids=open_ids[ok&~match]
    if np.count_nonzero(total)>0:
        fallback=np.median(neighbour[total>0]/total[total>0,None],axis=0)
    else:return None
    guess=neighbour/(total[:,None]+1.e-9)
    guess[total==0]=fallback
    if custom is None:
        # Bright dyed tips, ribbons and a dark fringe can share one texture.
        # Do not borrow a remote colour for a large unsupported island. A
        # strong change to a more saturated hue is a pigment change and
        # should stay in the albedo. Manual white masks remain authoritative.
        chroma=np.ptp(center,axis=1)-np.ptp(guess,axis=1)
        dye=(chroma>.125)&(np.ptp(center-guess,axis=1)>.15)
        if np.mean(total>0)<.28 or np.mean(dye)>.76:return None
        if dye.any():guess[dye]=center[dye]
    if srgb:
        residual=linear(center)-linear(guess)
    else:
        residual=center**2.2-guess**2.2
    residual=residual.clip(0.,min(.7,.012*(d_ref+6.)) if custom is None else 1.)
    if custom is None:
        k=np.clip((luma(center)*255.-shoulder+.38)/max(.98,.09*d_ref),0.,1.)
        residual*=k[:,None]
    else:
        mask=np.zeros((h,w),np.float32);mask[y[idc],x[idc]]=guide[idc]
        residual*=mask[p,q,None]
    ref=float(np.percentile(luma(residual),94.))
    if guard is not None:
        # Apply AFTER recovery. Painting out one lock must not re-fit nearby
        # samples or change which highlights were detected on a mirrored UV.
        a=np.minimum(((p+.5)*guard.shape[0]/h).astype(int),guard.shape[0]-1)
        b=np.minimum(((q+.5)*guard.shape[1]/w).astype(int),guard.shape[1]-1)
        residual*=np.clip(guard[a,b,None],0.,1.)
    energy=luma(residual)
    if ref<.006 or (energy>.006).sum()<8:return None
    uvmap=np.zeros((h,w,3),np.float32)
    uvmap[p,q]=residual
    # Inverse cylinder from sampled albedo pixels to head-local ribbon. Gather
    # mirrored charts independently. Splat through a tent and fill tiny holes.
    a=(angle[idc]*(.5/np.pi)+.5)*WIDTH-.5
    b=(z[idc]-FLOOR)*(HEIGHT/SPAN)-.5
    u=np.floor(a).astype(int);v=np.floor(b).astype(int);a=a-u;b=b-v
    val=uvmap[y[idc],x[idc]]
    accum=np.zeros((HEIGHT,WIDTH,3),np.float32)
    weights=np.zeros((HEIGHT,WIDTH),np.float32)
    for du,dv,contrib in [(0,0,(1-a)*(1-b)),(1,0,a*(1-b)),(0,1,(1-a)*b),(1,1,a*b)]:
        ids=((v+dv)%HEIGHT,(u+du)%WIDTH)
        np.add.at(weights,ids,contrib)
        for ch in range(3):np.add.at(accum[:,:,ch],ids,contrib*val[:,ch])
    r=accum/np.maximum(weights[:,:,None],.115)
    # Very high magnification UV triangles benefit from a footprint of 1.5 px.
    active=np.flatnonzero(weights.max(1)>0)
    if not len(active):return None
    j=slice(max(1,active[0]-4),min(HEIGHT-1,active[-1]+5))
    for axis in (1,0):
        reg=r[j]
        reg[:]=np.maximum(reg,.94*np.maximum(np.roll(reg,1,axis),np.roll(reg,-1,axis)))
        reg[:]=reg*.55+.225*(np.roll(reg,1,axis)+np.roll(reg,-1,axis))
    # Restore the UV texture's exact pixel footprint. A one-texel gutter is
    # placed only outside valid hair UVs, never across internal ink details.
    for shift,axis in ((-1,0),(1,0),(1,1),(-1,1)):
        m=np.roll(chosen,shift,axis)&(~members)
        y0,x0=np.nonzero(m)
        if axis:uvmap[y0,x0]=uvmap[y0,(x0-shift)%w]
        else:uvmap[y0,x0]=uvmap[(y0-shift)%h,x0]
    return uvmap,r,dict(n=int((energy>.006).sum()),height=round(focus,4),level=round(ref,6),base=float(base),peak=float(peak),width=int(w),coverage=round(float(len(p)/max(1,members.sum())),5))
