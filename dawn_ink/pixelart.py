# SPDX-License-Identifier: GPL-3.0-or-later
"""A deterministic, bottom-up RGBA sprite rasterizer. NumPy only."""
import numpy as np
import struct,zlib
def write_png(pixels):
    def pack(k,b):
        return struct.pack('>I',len(b))+k+b+struct.pack('>I',zlib.crc32(k+b)&0xffffffff)
    height,width,channels=pixels.shape
    if channels!=4 or pixels.dtype!=np.uint8:raise ValueError('精灵图需要 RGBA 8 位数据')
    data=b''.join(b'\0'+row.tobytes() for row in pixels[::-1])
    return (b'\x89PNG\r\n\x1a\n'+pack(b'IHDR',struct.pack('>IIBBBBB',width,height,8,6,0,0,0))+
            pack(b'sRGB',b'\0')+pack(b'IDAT',zlib.compress(data,6))+pack(b'IEND',b''))

def bounds(frame):
    if frame.ndim!=3 or frame.shape[2]!=4:raise ValueError('需要 RGBA 透明底图像')
    y,x=np.nonzero(frame[:,:,3]>.32)
    if not len(y):raise ValueError('未找到可见像素，请检查相机和选中角色')
    l,b,r,t=map(int,(x.min(),y.min(),x.max()+1,y.max()+1))
    if min(r-l,t-b)<4:raise ValueError('可见范围过小')
    return l,b,r,t

def grid(frame,h,line=True,region=None):
    l,b,r,t=region or bounds(frame)
    pad=int(line)
    ah=h-2*pad
    aw=max(1,round((r-l)*ah/(t-b)))
    if aw>2048 or ah>1024:raise ValueError('画幅过宽，请收紧相机或缩小输出高度')
    # Supersample premultiplied colour with an exact integer area kernel.
    xs=np.rint(np.linspace(l,r,aw+1)).astype(np.int32)
    ys=np.rint(np.linspace(b,t,ah+1)).astype(np.int32)
    a=np.clip(xs[:-1],l,r-1);c=np.maximum(a+1,xs[1:])
    f=np.clip(ys[:-1],b,t-1);j=np.maximum(f+1,ys[1:])
    sample=frame[b:t,l:r].copy()
    sample[:,:,:3]*=sample[:,:,3:4]
    def average(raw):
        accum=np.zeros((t-b+1,r-l+1),np.float64)
        np.cumsum(raw,axis=0,out=accum[1:,1:],dtype=np.float64)
        np.cumsum(accum[1:,1:],axis=1,out=accum[1:,1:])
        p=accum[j-b]-accum[f-b]
        return ((p[:,c-l]-p[:,a-l])/((j-f)[:,None]*(c-a)[None,:])).astype(np.float32)
    rgb=np.stack([average(sample[:,:,k]) for k in range(4)],2)
    alpha=rgb[:,:,3:4]
    mean=rgb[:,:,:3]/np.maximum(.001,alpha)
    centres=frame[((f+j-1)//2)[:,None],((a+c-1)//2)[None,:]]
    # A compact core retains small eye reflections and characteristic accents.
    # Average both core and footprint to avoid strobed single-texel details.
    core=centres[:,:,:3]
    weight=np.minimum(alpha,centres[:,:,3:4])**2*.31
    colour=mean+(core-mean)*weight
    coverage=alpha[:,:,0]
    mask=coverage>=.43
    # Keep isolated ribbons only with meaningful coverage and a neighbour.
    count=np.zeros_like(coverage)
    padded=np.pad(coverage,1)
    for dx,dy in ((-1,0),(1,0),(0,-1),(0,1)):
        count+=padded[1+dy:1+dy+ah,1+dx:1+dx+aw]>.28
    mask|=(coverage>.21)&(count>=2)
    if region is None:
        for row in (0,-1):
            if not mask[row].any():mask[row,np.argmax(coverage[row])]=True
    # Low-resolution colour contrast, without dithering or surface patterns.
    y=np.sum(colour*(.2126,.7152,.0722),axis=-1,keepdims=True)
    colour=np.clip((colour-y)*1.14+(y-.5)*1.075+.5,0,1).astype(np.float32)
    return np.pad(colour,((pad,pad),(pad,pad),(0,0))),np.pad(mask,pad)

def assign(samples,palette):
    scale=np.array([.94,1.21,.85],np.float32)
    tags=np.empty(len(samples),np.int32)
    error=np.empty(len(samples),np.float32)
    for j in range(0,len(samples),3072):
        x=samples[j:j+3072]
        dist=(((x[:,None]-palette)*scale)**2).sum(2)
        idx=dist.argmin(1)
        tags[j:j+len(x)]=idx
        error[j:j+len(x)]=dist[np.arange(len(x)),idx]
    return tags,error

def fit(samples,amount):
    # Compress samples into a weighted histogram before palette optimisation.
    if not len(samples):raise ValueError('没有可见角色')
    quant=(samples*31.+.5).astype(np.int32)
    keys=(quant[:,0]*32+quant[:,1])*32+quant[:,2]
    ids,rev,mass=np.unique(keys,return_inverse=True,return_counts=True)
    xy=np.stack([np.bincount(rev,weights=v)/mass for v in samples.T],1).astype(np.float32)
    n=min(len(xy),amount)
    colours=[xy[mass.argmax()]]
    nearest=np.full(len(xy),np.inf)
    for _ in range(n-1):
        nearest=np.minimum(nearest,(((xy-colours[-1])*(.94,1.21,.85))**2).sum(1))
        colours.append(xy[(nearest*mass**.37).argmax()])
    table=np.asarray(colours)
    for _ in range(7):
        which,_=assign(xy,table)
        total=np.bincount(which,weights=mass,minlength=n)
        alive=total>0
        update=np.stack([np.bincount(which,weights=v*mass,minlength=n)for v in xy.T],1)
        table[alive]=update[alive]/total[alive,None]
    return table

def finish(block,amount=32,ink=(.136,.102,.184),palette=None):
    rgb,mask=block
    pts=rgb[mask]
    if palette is None:palette=fit(pts,max(2,int(amount)-(ink is not None)))
    tags,_=assign(pts,palette)
    out=np.zeros((*mask.shape,4),np.uint8)
    out[mask,:3]=np.rint(255*palette[tags]).astype(np.uint8)
    out[mask,3]=255
    if ink is not None:
        margin=(np.roll(mask,1,0)|np.roll(mask,-1,0)|np.roll(mask,1,1)|np.roll(mask,-1,1))&~mask
        out[margin,:3]=np.rint(np.array(ink)*255).astype(np.uint8)
        out[margin,3]=255
    return out

def features(block,frame,marks,region,line=True):
    """Recover the expression at the projected pair of irises in small sprites."""
    if not marks or not marks.get('eyes'):return block
    image,inside=block
    pad=int(line)
    h,w=inside.shape
    l,b,r,t=region
    def xy(p):
        return ((p[0]-l)*(w-2*pad)/(r-l)+pad-.5,(p[1]-b)*(h-2*pad)/(t-b)+pad-.5)
    eyes=[xy(pt) for pt in marks['eyes']]
    gap=eyes[1][0]-eyes[0][0]
    if not 1.08<=gap<=14.:return block
    centre=(eyes[1][0]+eyes[0][0])*.5
    normal=(eyes[1][1]+eyes[0][1])*.5
    diameter=marks['eyes'][1][0]-marks['eyes'][0][0]
    def ink(x,y,col):
        if 0<=x<w and 0<=y<h and inside[y,x]:image[y,x]=col
    for i,(u,v) in enumerate(eyes):
        sign=i*2-1
        a,c=marks['eyes'][i]
        x=int(round(centre+sign*max(1.02,.5*gap)))
        y=int(round(v if gap>=3.7 else normal))
        if x<1 or y<1 or x>=w-1 or y>=h-1 or not inside[y,x]:continue
        patch=frame[max(0,round(c-.25*diameter)):round(c+.25*diameter),max(0,round(a-.20*diameter)):round(a+.20*diameter)]
        patch=patch[patch[:,:,3]>.68,:3]
        if len(patch)<4:continue
        light=patch@np.array([.2126,.7152,.0722])
        # Never stamp ink over a patch occluded by a pale lock or accessory.
        if np.percentile(light,6)>.70:continue
        dark=patch[light<=np.percentile(light,11)].mean(0)
        lash=np.minimum(dark*.73,[.29,.22,.32])
        saturated=patch[np.argmax((patch.max(1)-patch.min(1))*(.5+light))]
        iris=np.clip(saturated*1.20-.04,0,1)
        closed=marks['closed'][i]>.62
        if closed:
            ink(x,y,lash)
            if gap>=2.26:ink(x+sign,y,lash)
            if gap>5.8:ink(x-sign,y-1,lash)
            if gap>7.:ink(x+sign*2,y-1,lash)
        else:
            ink(x,y,lash)
            if gap>=2.36:
                ink(x,y-1,iris*.83)
            if gap>=4.4:
                ink(x+sign,y+1,lash)
                ink(x,y+1,lash)
                ink(x+sign,y,iris*.43)
            if gap>=6.4:
                ink(x-sign,y,np.array([1.,.985,.98]))
                ink(x+sign,y-1,iris)
                ink(x,y,iris*.55)
                ink(x+2*sign,y+1,lash)
            if gap>=8.:
                ink(x,y-2,iris)
                ink(x+sign,y-2,iris*.96)
                ink(x-sign,y+1,lash)
                ink(x,y,[1.,.985,.99])
    mouth=marks.get('mouth')
    if mouth and gap>=3.35 and marks['open']>.25:
        x,y=map(round,xy(mouth))
        if abs(x-centre)<gap*.52 and .37*gap<normal-y<1.33*gap:
            ink(x,y,[.49,.20,.225])
            if gap>5.2:ink(x+1,y,[.48,.155,.193])
            if gap>6.2:ink(x,y-1,[.86,.405,.445])
    return block

def hold_flicker(frames,filled=None):
    """Repair only single-frame low-contrast reversals inside the silhouette.

    The palette is never extended. A wink, a hard specular glint, a colour
    change which persists, or a change of alpha keeps its exact frame timing.
    """
    if len(frames)<5:return list(frames)
    result=list(frames)
    for k in range(1,len(frames)-1):
        prev,here,after=frames[k-1:k+2]
        bounce=((prev==after).all(2)&(prev!=here).any(2)&(here[:,:,3]==255)&(prev[:,:,3]==255))
        if filled is not None:bounce&=filled[k]&filled[k-1]&filled[k+1]
        if not bounce.any():continue
        idx=np.nonzero(bounce)
        diff=np.abs(prev[idx][:,:3].astype(np.int16)-here[idx][:,:3].astype(np.int16))
        close=(diff.max(1)<=39)&(diff.sum(1)<=82)
        # Never oscillate by changing both halves of a repeating A/B pattern.
        if k>1:close&=(result[k-1][idx]==prev[idx]).all(1)
        if close.any():
            dest=(idx[0][close],idx[1][close])
            out=here.copy()
            out[dest]=prev[dest]
            result[k]=out
    return result
