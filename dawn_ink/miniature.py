# SPDX-License-Identifier: GPL-3.0-or-later
"""Articulated miniature sculpt from rest-space surface samples. No fitted library."""
import math
import numpy as np
from . import pixelart as pa,minipixels as mp,voxelart as va

# Grid, padding, leg/torso height, skull height, shoulder span, boot centres,
# hand span, palette budget and additional room for tall ornaments.
SCALE={'CAMPUS':(64,3,35,18,5.,2.98,9.8,30,4.),
       'PUFF':(48,3,15,21,4.2,2.24,7.95,21,3.),
       'DETAIL':(96,4,62,22,8.,4.06,14.,45,5.)}
PIECES=('body','armL','armR','footL','footR','head','trail')

def hexcol(c):
    return bytes(np.clip(np.rint(np.asarray(c)*255),0,255).astype(np.uint8)).hex()

def map_rest(src,cut):
    little=cut=='PUFF';detail=cut=='DETAIL'
    N,bottom,chin,sk,shoulder,step,reach,budget,room=SCALE[cut]
    points,seg,colours,hair=src['samples']
    H=src['H'];U=src['unit'];base=src['base']
    low=src['chin'];eye=src['eyes'];mid=src['mid']
    joints=src['joints']
    available=N-2*bottom-2
    tall=max(0.,(src['apex']-low)/U-1.29)
    reserve=min(room+2.,tall*sk*.45)
    chin=int(round(min(chin,available-sk-min(reserve,3 if little else 5))))
    eyeh=chin+round(sk*(.328 if little else .309))
    if chin<7:raise ValueError('角色头饰过大，无法分配像素')
    nominal=low+1.255*U
    top=max(src['apex'],nominal+.007*U)
    hmax=min(available,chin+sk+max(0.,(top-nominal)*sk*.55/U))
    zhip=float(np.mean(np.asarray(joints['hip'])[:,2]))
    zhip=float(np.clip(zhip,base+.49*H,low-.075*H))
    ax=shoulder/(np.mean([abs(q[0]-mid[0])for q in joints['shoulder']])+1.e-6)
    ax=np.clip(ax,shoulder/(.089*H),shoulder/(.062*H))
    az=float(np.mean(np.asarray(joints['shoulder'])[:,2]))
    waist=round((.505 if little else .54 if not detail else .585)*chin)
    shoulderz=chin-(2 if little else 3 if not detail else 4)
    az=float(np.clip(az,zhip+.035*H,low-.012*H))
    height=points[:,2]
    X=points[:,0]-mid[0];Y=points[:,1]-mid[1]
    x=X*ax;y=Y*ax
    ankle=base+.093*H
    z=np.interp(height,[base,ankle,zhip,az,low,nominal,top],
                       [0.,.185*chin if little else .146*chin,waist,shoulderz,chin,chin+sk,hmax])
    part=seg.copy()
    # The shoulder and palm are anchored separately so a T or A rest pose
    # becomes a small relaxed stance without editing bones or rest layers.
    for k,side in enumerate((-1,1)):
        q=part==1+k
        a=np.array(joints['shoulder'][k]);b=np.array(joints['wrist'][k])
        vec=b-a;vec[1]=0
        length=max(.067*H,np.linalg.norm(vec));f=vec/length
        tangent=np.array([-side*f[2],0.,side*f[0]])
        qco=points[q]-a
        t=np.clip((qco@f)/length,-.2,1.43)
        rr=qco@tangent
        east=(reach-shoulder)
        down=chin*(.353 if little else .371 if detail else .39)
        thick=(1.13 if detail else 1.2 if little else 1.22)*ax
        unit=math.hypot(down,east)
        x[q]=side*(shoulder+east*t+rr*thick*down/unit+1.12*np.sin(t*math.pi))
        y[q]=Y[q]*thick-np.clip(t,0.,1.3)**2*(1. if little else 2.45 if detail else 1.65)
        z[q]=shoulderz-down*t+rr*thick*east/unit
        q=part==3+k
        hip=joints['hip'][k]
        over=np.clip((ankle+.092*H-height[q])/(.108*H),0.,1.)
        centre=(hip[0]-mid[0])
        sx=(X[q]-centre)*ax*(.81 if little else .94)
        x[q]=step*side+sx*(.91+.21*over)+side*.33*over
        y[q]=Y[q]*(ax*(.90+.035*over))
        if little:y[q]=y[q]*.79
    # Dense head geometry keeps its actual cut, ornaments, and asymmetric locks.
    head=(part==5)|(height>low+.20*U)
    part[head]=5
    a0=.82 if little else .858
    rawx=X*sk*a0/U;rawy=Y*sk*(a0*.938)/U
    def retain(v,r,p):
        return np.sign(v)*(np.minimum(abs(v),r)+np.maximum(0.,abs(v)-r)*p)
    vx=retain(rawx,sk*.54,.55 if little else .71)
    vy=retain(rawy,sk*.52,.50 if little else .65)
    deep=np.clip((low-height)/(.135*H),0.,1.)
    vx=vx*(1.-deep)+X*ax*1.16*deep;vy=vy*(1.-deep)+Y*ax*1.11*deep
    x[head]=vx[head];y[head]=vy[head]
    # Monotonic mapping keeps locks below the chin from folding onto themselves.
    span=np.clip((chin-z)/chin,0.,1.)
    downward=z-chin*(.098 if little else .055)*(1.-np.exp(-span*9.))*(1.-span)
    extra=min(.145*sk,max(0.,(top-nominal)*sk*.25/U))
    hzz=np.interp(height,[low,eye,nominal,top],[chin,eyeh,chin+sk-extra,hmax])
    z[head]=np.where(height[head]<low,downward[head],hzz[head])
    # Compress overlong free-flowing parts around the same volume on all views.
    between=np.sqrt(x*x+y*y)
    limit=N//2-3
    factor=np.minimum(1.,(limit-1.)/np.maximum(1.,between))
    x*=factor;y*=factor
    z=np.clip(z,0.,available)
    if little:
        # Preserve a gap between the soles and the lowest layer of clothing.
        z=np.where(((part==0)|(part==6))&(z>.8)&(z<waist),
                   z+np.minimum(1.24,np.maximum(0.,waist-z)*.34),z)
    # Hands should finish next to the silhouette, even on a wide skirt.
    for k,s in enumerate((-1,1)):
        sel=part==k+1
        if sel.any():
            y[sel]-=np.clip((shoulderz-z[sel])/max(1.,chin*.37),0,1)*(1.22 if little else 1.95)
    xyz=np.column_stack((x,y,z))
    pivots=dict(body=[0,0,int(waist)],head=[0,0,int(chin)],trail=[0,3,int(waist)])
    for sign,lab in ((-1,'L'),(1,'R')):
        pivots['arm'+lab]=[round(sign*shoulder),0,int(shoulderz)]
        pivots['foot'+lab]=[round(sign*step),0,int(waist)]
    return (xyz,part),dict(grid=N,kind=cut,bottom=bottom,pivots=pivots,ink=True),int(eyeh)

def cluster(xyz,part,src,cut,chin):
    N,bot,_,sk,_,_,_,budget,_=SCALE[cut]
    cloud,seg,rgb,hair=src['samples']
    a=np.floor(xyz+.50).astype(np.int32)
    sample=a+np.array([N//2,N//2,0])
    x,y,z=sample.T
    addresses=x+N*(y+N*z)
    length=N*N*N
    dist=np.sum((xyz-a)**2,axis=1)
    # Area-aware weighted occupancy. UV borders that share cells vote only once.
    weight=(1.08-dist).astype(np.float32)
    hist=np.bincount(addresses,weights=weight,minlength=length)
    keep=np.flatnonzero(hist>.03)
    mass=hist[keep]
    box=np.column_stack((keep%N-N//2,keep//N%N-N//2,keep//(N*N))).astype(np.int32)
    mark=np.stack([np.bincount(addresses[part==k],weights=weight[part==k],minlength=length)[keep] for k in range(len(PIECES))],1)
    tags=mark.argmax(1)
    colours=np.stack([np.bincount(addresses,weights=rgb[:,k]*weight,minlength=length)[keep]/mass for k in range(3)],1)
    # Remove floaters and close one-voxel seams within each rigid part.
    lookup=np.full(length,-1,np.int32);lookup[keep]=np.arange(len(keep))
    delta=np.array([1,-1,N,-N,N*N,-N*N])
    neighbor=lookup[(keep[:,None]+delta[None,:])%length]
    count=(neighbor>=0).sum(1)
    valid=(count>0)|(mass>4)
    lookup[keep[~valid]]=-1
    adj_same=(neighbor>=0)&(tags[neighbor]==tags[:,None])
    chroma=np.max(np.abs(colours[neighbor]-colours[:,None,:]),2)
    blend=adj_same*np.clip(1.-chroma/.29,0.,1.)
    b=blend.sum(1,keepdims=True)
    colours=(colours*2.2+(colours[neighbor]*blend[:,:,None]).sum(1))/(2.2+b)
    # A subtle value ramp makes the surface readable at game size.
    mix=colours.mean(1,keepdims=True)
    colours=np.clip((mix-.51)*1.12+.545+(colours-mix)*1.20,0.,1.)
    # Quantized key and bounce, with one broken band on the upper locks.
    radius=sk*.48
    dx=box[:,0]/radius;dy=box[:,1]/radius;t=(box[:,2]-chin)/sk
    crown=(tags==5)
    locks=crown&(np.bincount(addresses,weights=hair*weight,minlength=length)[keep]>.40*mass)
    if not np.any(locks):locks=crown&(t<1.02)
    # Shift a highlight half a cell at neighboring clumps to break the stripe.
    phase=np.arctan2(box[:,0],-box[:,1])
    comb=.43*np.cos(phase*13.-t*2.)+.57*np.cos(phase*8.+t*3.)
    light=.96*(t-.37)-.19*dx-.11*dy+.092*comb
    shadow=np.array([.21,.115,.30])
    key=np.where(light<.02,.60,np.where(light<.25,.79,np.where(light<.50,.918,.997)))
    key=np.where(t<0,.635,key)
    colour=colours[locks]
    colours[locks]=shadow+(colour-shadow)*key[locks,None]
    band=.697-.104*dx**2+.027*np.sin(box[:,0]*1.81+box[:,1]*.42)
    gleam=locks&(abs(t-band)<.042)&(light>.1)&(dy<.39)
    colours[gleam]=.53*colours[gleam]+.47*np.array([1.,.962,.97])
    notch=locks&(comb<-.63)&(t<.713)&(t>.03)
    colours[notch]=.8*colours[notch]+.2*shadow
    body=~crown
    k=np.where(dy<-.268,1.,np.where(dy<.103,.93,.802))
    k*=np.where(dx<-.39,1.022,np.where(dx>.43,.90,1.))
    v=(box[:,2]-chin*.40)/chin
    k*=np.where((v>.414)&(v<.56),.89,1.)
    colours[body]=shadow*.85+(colours[body]-shadow*.85)*k[body,None]
    colours=np.clip(colours,0.,1.)
    dark=np.array([.132,.101,.174])
    colours=np.maximum(colours,dark[None,:])
    tags=tags[valid];colours=colours[valid];box=box[valid]
    if len(box)<28:raise ValueError('有效角色体素过少')
    palette=pa.fit(colours.astype(np.float32),budget)
    ids=pa.assign(colours,palette)[0]
    pal=[hexcol(c) for c in palette]
    clouds={k:{}for k in PIECES}
    for pos,k,c in zip(box.tolist(),tags.tolist(),ids.tolist()):
        clouds[PIECES[k]][tuple(pos)]=pal[c]
    return clouds

def portrait(parts,m,eye,irises):
    name=m['kind'];q=name=='PUFF';d=name=='DETAIL'
    N,bot,chin,sk,_,_,_,budget,_=SCALE[name]
    chin=m['pivots']['head'][2]
    table=parts['head']
    eyes=np.asarray(irises)
    primary=hexcol(eyes.mean(0))
    eye0=va.tint(primary,'251b35',.59);hl=va.tint(primary,'83e8ff',.59)
    deep='302237';wash='ffe4d3';sun='ffe9d6';red='fe9d91'
    width=round(sk*.376)
    spread=(4 if q else 3 if not d else 4)
    height=sk*.427;cy=chin+height*.94
    # An opaque cheek volume hides double mouth surfaces and brow planes. Its
    # front cap is flatter than the rear. The fringe and profile live outside.
    fore=sk*.407
    for z in range(chin,chin+int(height*2)+1):
        rel=(z-cy)/height
        if abs(rel)>=1:continue
        r=(max(0,1.-abs(rel)**2.46))**.419
        for x in range(-width,width+1):
            f=abs(x)/(width*r)
            if f>1:continue
            g=(max(0,1.-f**2.5))**.408
            front=-int(round(fore*g*r))
            for y in range(front,int(round(sk*.28*r*g))+1):
                xyz=x,y,z
                if y<=0:table.setdefault(xyz,wash if z>chin and abs(x)<width-1 else 'fac1ac')
    center={}
    for x,y,z in table:
        a=(x,z)
        if y<center.get(a,10000):center[a]=y
    colors=[]
    def paint(mood):
        out={}
        def dot(x,z,c):
            y=center.get((x,z))
            if y is not None and y<0:
                for k in range(2):
                    if (x,y+k,z)in table:out[x,y+k,z]=c
        # Consistent face opening. Keep characteristic long bangs above the eyes.
        for j in range(-4 if d else -3,3 if d else 2):
            w=spread+(2 if d or q else 1)
            if j<=(-3 if d else -2):w-=1
            if j<=(-4 if d else -3):w-=1
            for x in range(-w,w+1):
                dot(x,eye+j,'ffd0b5' if (abs(x)==w and j<0) or j==-4 else sun)
        for j,s in enumerate((-1,1)):
            ink=va.tint(hexcol(eyes[j]),deep,.64)
            iris=va.tint(hexcol(eyes[j]),'61549c',.08)
            spec=va.tint(iris,'76f2fc',.57)
            shut=mood in (2,3) or (mood==1 and s>0)
            if shut:
                shape=['    ',' ii ','i  i','pp  ']if mood!=3 else ['    ','i  i',' ii ','pp  ']
            elif d:shape=[' iii','iowi','souu','suua','sspp']
            elif q:shape=[' ii ',' oi ',' oi ',' pp ']
            else:shape=[' ii',' wo',' wu','  p']
            pal=dict(i=deep,o=ink,u=iris,w='fffef4',s=sun,p=red,a=spec)
            for t,row in enumerate(shape):
                for k,v in enumerate(row):
                    if v in pal:dot((spread-1+k)*s,eye+(2 if d and not shut else 1)-t,pal[v])
            if not shut:dot((spread+1)*s,eye-2,red)
        if mood==4:
            dot(0,eye-2,'bd4759');dot(0,eye-3,'f57871')
        elif mood in (1,2) or d:dot(0,eye-2,'bf525b')
        return out
    for i in range(5):colors.append(paint(i))
    table.update(colors[0])
    m['iris']=[eye,spread,spread,int(round(fore*.79)),deep,eye0,primary,hl,sun,red]
    m['gaze']=[hexcol(c) for c in eyes]
    delta=[{p:c for p,c in v.items() if c!=table.get(p)} for v in colors[1:]]
    return delta

def build(src,cut):
    (xyz,zone),m,eye=map_rest(src,cut)
    parts=cluster(xyz,zone,src,cut,m['pivots']['head'][2])
    delta=portrait(parts,m,eye,src['irises'])
    # Interior voxels are redundant, except where an expression changes color.
    for k,cloud in parts.items():
        if not cloud:continue
        active=mp.shell(cloud)
        parts[k]={key:cloud[key]for key in active}
    return mp.pack_rgb(parts,m,delta)
