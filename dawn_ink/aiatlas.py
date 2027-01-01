# SPDX-License-Identifier: GPL-3.0-or-later
"""Read a turnaround drawn on a plain white or transparent background.
Images enter as top-down RGBA. Voxel coordinates have +Z upwards.
"""
import numpy as np
from . import aiplan,pixelart as pa

SIZES={'CAMPUS':(64,3,56,51),'PUFF':(48,3,40,39),'DETAIL':(96,4,86,81)}
EMPTY=255

def exterior(walkable):
    # Flood via horizontal runs, including vertical adjacency. White enclosed
    # hair, cuffs and catchlights are material even against a white background.
    h,w=walkable.shape
    diff=np.diff(np.pad(walkable.astype(np.int8),((0,0),(1,1))),axis=1)
    ys,start=np.where(diff==1);_,end=np.where(diff==-1)
    if len(start)>95000:raise ValueError('背景噪点过多，请提供纯色或透明底图集')
    parent=list(range(len(start)+1))
    def find(k):
        while parent[k]!=k:
            parent[k]=parent[parent[k]];k=parent[k]
        return k
    def union(a,b):
        a=find(a);b=find(b)
        if a!=b:parent[max(a,b)]=min(a,b)
    offsets=np.r_[0,np.cumsum(np.bincount(ys,minlength=h))]
    for i,(y,a,b) in enumerate(zip(ys,start,end)):
        if y==0 or y==h-1 or not a or b==w:union(0,i+1)
    for y in range(1,h):
        p=offsets[y-1];q=offsets[y]
        for i in range(offsets[y],offsets[y+1]):
            while p<q and end[p]<=start[i]:p+=1
            j=p
            while j<q and start[j]<end[i]:
                union(i+1,int(j)+1);j+=1
    hit=np.zeros_like(walkable)
    for i,(y,a,b)in enumerate(zip(ys,start,end)):
        if find(i+1)==0:hit[y,a:b]=True
    return hit

def silhouette(rgba):
    h,w=rgba.shape[:2]
    if rgba.dtype!=np.uint8 or rgba.shape!=(h,w,4) or not 400<=w<=4096 or not 300<=h<=4096 or w*h>11000000:
        raise ValueError('需要宽 400–4096、高 300–4096、最多 1100 万像素的 PNG 图集')
    alpha=rgba[:,:,3]
    edges=np.concatenate((rgba[:3].reshape(-1,4),rgba[-3:].reshape(-1,4),
                           rgba[:,:3].reshape(-1,4),rgba[:,-3:].reshape(-1,4)))
    if np.median(edges[:,3])<70:
        active=alpha>=116
    else:
        sample=np.median(edges[:,:3],axis=0).astype(np.int16)
        spread=np.max(abs(rgba[:,:,:3].astype(np.int16)-sample),2)
        # Ignore near-white encoder variation and low-opacity edges.
        ground=(spread<=23)|(alpha<62)
        active=~exterior(ground)&(alpha>=80)
    nt=neighbors(active)
    active&=(nt>=2)
    fraction=active.mean()
    if not .035<fraction<.725:raise ValueError('角色与背景分离失败，请检查是否有独立白底或透明间隔')
    return active

def neighbors(mask):
    a=np.pad(mask.astype(np.int16),1)
    h,w=mask.shape
    return sum(a[i:i+h,j:j+w] for i in range(3) for j in range(3)if (i,j)!=(1,1))

def splits(sample,num):
    if num==1:return [0,len(sample)]
    pitch=len(sample)/num
    out=[0]
    mx=np.max(sample)
    for k in range(1,num):
        x=k*pitch
        lo,hi=int(x-.29*pitch),int(x+.29*pitch)+1
        part=sample[lo:hi];valid=part<=max(1,mx*.009)
        # Maximize uninterrupted gutter width. Absolute grid spacing is a
        # weak prior because a generated row is often slightly off centre.
        cuts=np.flatnonzero(np.diff(np.r_[0,valid,0])).reshape(-1,2)
        choices=[(abs(lo+.5*(a+b)-x)-min(.2*pitch,b-a)*.83,int(round(lo+(a+b)*.5))) for a,b in cuts if b-a>=2]
        if not choices:
            val=lo+np.argmin(part+np.abs(np.arange(lo,hi)-x)*.25)
            if sample[val]>.145*mx:raise ValueError('相邻角色挤在一起或图集行列不符，请核对合图规格')
        else:val=min(choices)[1]
        out.append(int(val))
    return out+[len(sample)]

def regions(rgba,mode):
    active=silhouette(rgba)
    cols,rows,defs=aiplan.layout(mode)
    lines=splits(active.sum(1),rows)
    result=[]
    for y,(a,b)in enumerate(zip(lines,lines[1:])):
        slices=splits(active[a:b].sum(0),cols)
        heights=[]
        for x,(l,r)in enumerate(zip(slices,slices[1:])):
            m=active[a:b,l:r]
            threshold=max(1,int(.005*min(m.shape)))
            ys=np.flatnonzero(m.sum(1)>=threshold)
            xs=np.flatnonzero(m.sum(0)>=threshold)
            if len(ys)<(b-a)*.39 or len(xs)<(r-l)*.12 or m.mean()<.031:
                raise ValueError(f'第 {y+1} 行第 {x+1} 列没有完整人物，请核对视图数量')
            top,bottom=int(ys.min()+a),int(ys.max()+a+1)
            left,right=int(xs.min()+l),int(xs.max()+l+1)
            if right-left>(bottom-top)*1.38:raise ValueError('检测到过宽的单格，请检查生成图的列数')
            heights.append(bottom-top)
            result.append(((left,top,right,bottom),rgba[top:bottom,left:right,:3],active[top:bottom,left:right]))
        if min(heights)<max(heights)*.62:raise ValueError('同一行的角色高度差异过大，可能缺少视角')
    return defs,result

def pivot(mask,a):
    # Use the skull centroid as a stable axis, independent of tails and weapons.
    h,w=mask.shape
    def center(lo,hi):
        v=mask[round(h*lo):round(h*hi)]
        span=v.sum(1)>0
        left=np.argmax(v,axis=1);right=w-np.argmax(v[:,::-1],axis=1)
        return float(np.median((left[span]+right[span])*.5)) if span.any() else w*.5
    head=center(.222,.385)
    body=center(.419,.638)
    bottom=center(.919,.994)
    if a in (0,180):return head*.53+bottom*.38+body*.09
    if a in (90,270):return head*.80+bottom*.20
    return head*.65+bottom*.30+body*.05

def reduce_panel(piece,n,tall,ang):
    box,rgb,m=piece
    h,w=m.shape
    cx=pivot(m,ang)
    spacing=h/tall
    across=max(spacing,max(w-cx,cx)/(n*.5-2))
    bins=5
    off=(np.arange(bins)+.5)/bins-.5
    rays=np.rint(cx-.5+(np.arange(n)-n//2)[:,None]*across+off[None,:]*across).astype(int)
    rows=np.rint((np.arange(tall)[:,None]+.5+off[None,:])*spacing-.5).astype(int)
    keep=(rays>=0)&(rays<w)
    y=np.clip(rows,0,h-1);x=np.clip(rays,0,w-1)
    X=x[None,:,None,:];Y=y[:,None,:,None]
    sub=rgb[Y,X].astype(np.float32)
    active=m[Y,X]&keep[None,:,None,:]
    sample=np.exp(-3.6*(np.square(off[:,None])+np.square(off[None,:])))
    weights=sample*active
    area=weights.sum((2,3))
    filled=(area>=sample.sum()*.315)
    filled|=(neighbors(filled)>=6)&(area>0)
    filled&=neighbors(filled)>=1
    # A representative sample keeps isolated eye glints and one-pixel piping
    # crisp. Use the centre to break ties at solid-color boundaries.
    avg=(sub*weights[:,:,:,:,None]).sum((2,3))/np.maximum(area[:,:,None],.0001)
    delta=np.square(sub-avg[:,:,None,None,:]).sum(4)
    pick=(delta+np.square(1.-sample[None,None,:,:])*2900+~active*1.e6).reshape(tall,n,-1).argmin(2)
    a,b=np.indices((tall,n))
    choice=sub.reshape(tall,n,-1,3)[a,b,pick]
    color=np.rint(.77*choice+.23*avg)
    return filled[::-1].copy(),np.clip(color[::-1],0,255).astype(np.uint8)

def process(rgba,mode):
    specs,pieces=regions(rgba,mode)
    result={}
    for kind,order in specs.items():
        n,pad,h,amount=SIZES[kind]
        views={}
        for i,ang in order:views[ang]=reduce_panel(pieces[i],n,h,ang)
        # Without a second profile only the unseen profile is inferred. Both
        # front diagonals always use distinct observations from the artwork.
        if 270 not in views:
            mask,c=views[90]
            views[270]=tuple(np.roll(x[:,::-1],1,axis=1) for x in (mask,c))
        masks=np.stack([views[a][0] for a in aiplan.SIX])
        colors=np.stack([views[a][1] for a in aiplan.SIX])
        live=colors[masks].astype(np.float32)/255.
        pal=pa.fit(live,amount)
        labels=np.full(masks.shape,EMPTY,np.uint8)
        labels[masks]=pa.assign(live,pal)[0].astype(np.uint8)
        result[kind]=(labels,np.rint(pal*255).astype(np.uint8))
    return result,[k[0]for k in pieces]
