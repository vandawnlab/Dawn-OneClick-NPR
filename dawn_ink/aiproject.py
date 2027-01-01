# SPDX-License-Identifier: GPL-3.0-or-later
"""Rotating, depth-tested projection. All samples live on 3D part surfaces."""
import math
import numpy as np
from . import minipixels as mp, aiplan,aiatlas

STEPS=(*aiplan.SIX,360)
def facing(angle):
    angle=angle%360
    a=max(i for i,v in enumerate(STEPS[:-1]) if v<=angle)
    t=(angle-STEPS[a])/(STEPS[a+1]-STEPS[a])
    return a,(a+1)%6,t

def charts(pkg):
    meta,parts,pal,_=pkg
    n=meta['grid']
    if '_ink_uv' in meta:return meta['_ink_uv']
    # Rebuild six cylindrical texture charts strictly from per-vertex samples.
    lut=np.full((6,n,n),255,np.uint8)
    angles=np.deg2rad(np.array(aiplan.SIX))
    C=np.cos(angles)[:,None];S=np.sin(angles)[:,None]
    for key,(v,_) in parts.items():
        x,y,z=v.T.astype(np.int32)
        uv=meta['directional'][key]
        p=np.rint(C*x-S*y).astype(int)+n//2
        for i in range(6):
            valid=(uv[i]!=255)&(p[i]>=0)&(p[i]<n)&(z>=0)&(z<n)
            lut[i,z[valid],p[i,valid]]=uv[i,valid]
    occ=lut!=255
    lo=np.argmax(occ,axis=2);hi=n-1-np.argmax(occ[:,:,::-1],axis=2)
    ctr=(lo+hi)*.5-n//2
    rad=np.maximum(.5,(hi-lo+1.)*.5)
    rad[~occ.any(2)]=0.
    # Signed coverage travels with each cell. Close support should outweigh
    # distant disocclusions, even if a long accessory appears on opposite sides.
    from . import aivolume
    def dist(mask):return aivolume.distance(np.where(mask,0,255).astype(np.uint8))
    field=dist(~occ)-dist(occ)
    field-=.5*np.sign(field)
    levels=np.arange(n)
    neck=meta['pivots']['head'][2]
    body=np.clip((neck-levels)/max(2.,.14*n),0.,1.)
    # Keep the core of each body ring near the skeleton when one side has
    # more fringe, a tail or a bag. Only the UV bounds are regularized.
    centers=ctr+body*(np.clip(ctr,-.027*n,.027*n)-ctr)
    widths=rad+body*(np.minimum(rad,.153*n)-rad)
    kernel=np.array([1,2,3,3,3,2,1])/15.
    def smooth(table):
        return np.array([np.convolve(np.pad(q,(3,3),mode='edge'),kernel,mode='valid') for q in table])
    meta['_ink_uv']=(lut,smooth(ctr),field,body,centers,widths,smooth(centers),smooth(widths))
    return meta['_ink_uv']

def rigid_edge(xyz,rigid,rel,n):
    # Darken only cells at the silhouette of the current projection. An
    # entirely dark outer shell would hide the albedo at every angle.
    v=xyz[rigid]
    theta=math.radians(rel)
    u=np.floor(v[:,0]*math.cos(theta)-v[:,1]*math.sin(theta)+.5)
    z=v[:,2].astype(int)
    left=np.full(n,n*2.,np.float32);right=-left
    np.minimum.at(left,z,u);np.maximum.at(right,z,u)
    span=right[z]-left[z]
    return ((u==left[z])&(span>=2))|((u==right[z])&(span>=3))

def sample(pkg,key,xyz,base,palette,rel,pitch):
    cut=pkg[0]
    n=cut['grid']
    uv=cut['directional'][key] if key is not None else cut['_flat'][2]
    rigid=None
    if cut.get('rigid_tail') and key in (None,'trail'):
        rigid=(uv==255).all(axis=0)
        trail=palette[base[rigid]]
        trail[rigid_edge(xyz,rigid,rel,n)]=palette[pkg[3]['edge']]
    i,j,t=facing(rel)
    if min(t,1-t)<.00005 and abs(pitch)<.05:
        ids=uv[i if t<.5 else j]
        valid=ids!=255
        rgba=palette[np.where(ids==255,base,ids)]
        if rigid is not None:
            valid|=rigid
            rgba[rigid]=trail
        return rgba,valid
    lut,ctr,field,body,centers,widths,smc,smr=charts(pkg)
    theta=math.radians(rel)
    x,y,z=xyz.T
    z=z.astype(np.int32)
    # Tangential UV correction. For each rolling ring on the physical shell,
    # minimize texture stretch across the border between tangent directions.
    u=np.floor(x*math.cos(theta)-y*math.sin(theta)+.5)
    dep=x*math.sin(theta)+y*math.cos(theta)
    mid=centers[i]*(1-t)+centers[j]*t
    radius=widths[i]*(1-t)+widths[j]*t
    smid=smc[i]*(1-t)+smc[j]*t
    sradius=smr[i]*(1-t)+smr[j]*t
    visible=(radius[z]>.01)
    height=z/max(1,cut['pivots']['head'][2])
    def tex(a):
        # Geometry-dependent local projection rather than two layered images.
        d=math.sin(math.radians(rel-STEPS[a]))
        radius0=widths[a,z]
        front=np.clip(-dep/np.maximum(1.,radius[z]),0.,1.2)
        localr=.25*radius0+.75*smr[a,z]
        radial=np.clip(u/np.maximum(1.,localr*1.15),-1,1)
        toward_front=(i in (0,1,4,5))
        turn=(1.-radial**2)*np.minimum(localr,n*.17)*d
        step=turn*np.where(height>=1.,.59 if toward_front else .36,.21)*(.895+.105*front)
        shift=.2*(centers[a,z]-mid[z])+.8*(smc[a]-smid)[z]
        contrast=.17*(radius0-radius[z])+.83*(smr[a]-sradius)[z]
        coord=u+shift+radial*contrast*.44-step
        p=np.clip(np.floor(coord+n//2+.5).astype(np.int32),0,n-1)
        other=np.clip(p+np.sign(coord+n//2-p).astype(np.int32),0,n-1)
        part=np.abs(coord+n//2-p).clip(0.,1.)
        distance=(1.-part)*field[a,z,p]+part*field[a,z,other]
        return lut[a,z,p],distance
    # Let a moving line of visibility hand texels from one tangent chart to
    # the next as the surface turns. Keep a single exact palette ID per cell.
    # The oblique of an earlier heading recedes at the right silhouette.
    (a,da),(b,db)=tex(i),tex(j)
    cross=(u-mid[z])/np.maximum(1.,.45*radius[z]+.55*sradius[z])
    across=np.clip(.87*cross,-1.,1.)
    if i==2:frontier=.37+.295*across
    elif i==3:frontier=.63+.295*across
    else:frontier=.5+.435*across
    # Condition silhouette changes on agreement between neighboring views;
    # never randomize visibility or crossfade two sprites.
    imbalance=np.clip((ctr[j]-ctr[i])[z]/(.065*n),-1.,1.)
    lower=body[z]
    sweep=lower*np.abs(imbalance)
    frontier=frontier*(1.-sweep)+sweep*(.5+.315*imbalance*across)
    depth=.084*np.sin((z+.11*u)*math.tau/n*1.6)+.035*across+.23*lower*imbalance*across
    cut_t=np.clip(t-4*t*(1.-t)*depth,0.,1.)
    strength=da*(1.-cut_t)+db*cut_t
    strength-=sweep*4.*t*(1.-t)*.10*np.abs(da-db)
    select=np.where(((t<frontier)&(a!=255))|(b==255),a,b)
    select=np.where(strength>-.22*4*t*(1.-t),select,255)
    hold=select!=255
    color=palette[np.where(hold,select,base)]
    mask=visible&hold
    if rigid is not None:
        color[rigid]=trail
        mask|=rigid
    return color,mask

def flat(pkg):
    # Unposed meshes can evaluate their common orientation in a single call,
    # preserving the ordering of cells for coincident hits and material baking.
    cut,parts,_,_=pkg
    if '_flat' not in cut:
        cut['_flat']=(np.concatenate([v for v,_ in parts.values()]),
                      np.concatenate([table[0] for _,table in parts.values()])[None],
                      np.concatenate([cut['directional'][k] for k in parts],axis=1))
    return cut['_flat'][:2]

def draw(pkg,yaw,pitch,pose=None):
    cut,parts,palette,index=pkg
    n=int(cut['grid']);u=n//2;c=u-cut['bottom']
    q=[];cs=[]
    rig=pose and cut.get('articulated')
    axes=[];part_ids=[]
    pieces=parts if pose else {None:flat(pkg)}
    for key,(v,table)in pieces.items():
        alpha=yaw
        xyz=v
        if pose:
            rot,offset=pose.get(key,((0.,0.,0.),(0.,0.,0.)))
            m=mp.rot(rot[2],2)@mp.rot(rot[1],1)@mp.rot(rot[0],0)
            origin=np.asarray(cut['pivots'][key],np.float32)
            xyz=(v-origin)@m.T+origin+np.array(offset,np.float32)
            alpha+=math.degrees(rot[2])
        color,valid=sample(pkg,key,v,table[0],palette,alpha,pitch)
        if rig:
            part_ids.append(np.full(int(valid.sum()),len(axes),np.int16))
            axes.append(m)
        q.append(xyz[valid]);cs.append(color[valid])
    x,y,z=np.concatenate(q).T
    rgba=np.concatenate(cs)
    a,b=math.radians(yaw),math.radians(pitch)
    C,S=math.cos(a),math.sin(a);cx,sx=math.cos(b),math.sin(b)
    U=x*C-y*S;D=x*S+y*C;V=(z-c)*cx+D*sx;D=D*cx-(z-c)*sx
    xx=np.floor(U+.5).astype(np.int32)+u;zz=np.floor(V+.5).astype(np.int32)+u
    ok=(xx>=0)&(xx<n)&(zz>=0)&(zz<n)
    q=(zz*n+xx)[ok]
    delta=(xx-u-U)
    # Intersect the projected square face with the centre of this pixel.
    xi=(-.5-np.sign(S)*C*delta)/max(.00001,abs(S))
    yi=(-.5+np.sign(C)*S*delta)/max(.00001,abs(C))
    depth=(D+np.maximum(xi,yi)+np.abs(delta)*.014)[ok].astype(np.float32)
    zbuf=np.full(n*n,1.e6,np.float32)
    np.minimum.at(zbuf,q,depth)
    hit=depth<=zbuf[q]+.00001
    target=np.zeros((n*n,4),np.uint8)
    target[q[hit]]=np.rint(rgba[ok][hit]).astype(np.uint8)
    if rig and len(U):
        from . import gridcast
        view=gridcast.camera(C,S,cx,sx)
        zbuf,owner,side,_=gridcast.project(U,V,D,n,[view@R for R in axes],np.concatenate(part_ids))
        keep=owner>=0
        target.fill(0)
        target[keep]=np.rint(rgba[owner[keep]]).astype(np.uint8)
    frame=target.reshape(n,n,4);from_z=zbuf.reshape(n,n)
    i,j,f=facing(yaw)
    amount=max(min(f,1-f),min(.5,abs(pitch)*.035))
    if amount>.0002 or pose:
        mask=frame[:,:,3]>0
        card=[];near=[]
        for ax in (0,1):
            for k in (1,-1):
                card.append(np.roll(mask,k,axis=ax))
                near.append(np.roll(from_z,k,axis=ax))
        hit=np.stack(card).sum(0)
        missing=(hit>=4)&~mask
        if missing.any():
            # Only close enclosed sub-pixel gaps in the depth samples.
            nearest=np.min(near,axis=0)
            for k,(axis,step) in enumerate(((0,1),(0,-1),(1,1),(1,-1))):
                choose=missing&(nearest==near[k])
                frame[choose]=np.roll(frame,step,axis=axis)[choose]
        mask=frame[:,:,3]>0
        # Any connected line with four or more pixels contributes at least
        # four samples inside this radius, even at the very tip. Only reject
        # unsupported fragments, never erode a strand or shrink the contour.
        box=np.pad(mask,((4,3),(4,3))).cumsum(0,dtype=np.int32).cumsum(1,dtype=np.int32)
        mass=box[7:,7:]-box[:-7,7:]-box[7:,:-7]+box[:-7,:-7]
        frame[(mass<4)|(aiatlas.neighbors(mask)==0)]=0
    return frame
