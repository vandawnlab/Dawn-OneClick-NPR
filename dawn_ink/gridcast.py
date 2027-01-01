# SPDX-License-Identifier: GPL-3.0-or-later
"""Ray test rotated unit cells in each bone frame on a fixed square pixel grid."""
import math
import numpy as np

def camera(cx,sx,cy,sy):
    return np.array(((cx,-sx,0),(sy*sx,sy*cx,cy),(cy*sx,cy*cx,-sy)),np.float32)

def frame(u,v,n):
    """Track only at the margins. No history needed for scrubbing/backward renders."""
    low=np.array([u.min(),v.min()])
    high=np.array([u.max(),v.max()])
    # Leave room for the keyline on all four sides. Use constant magnification
    # throughout ordinary moves; widen only for a spread pose wider than the card.
    scale=min({48:.929,64:.967}.get(n,.99),(n-5.65)/max(float(max(high-low)),1.))
    drift=np.maximum(-n*.5+2.31-low*scale,np.minimum(n*.5-3.31-high*scale,np.zeros(2,np.float32)))
    return scale,drift

def project(u,v,depth,n,axes,parts):
    scale,drift=frame(u,v,n)
    x=u*scale+drift[0];y=v*scale+drift[1]
    basis=np.stack(axes)[np.asarray(parts,dtype=np.int32)]
    dims=np.sum(np.abs(basis[:,:2]),axis=2)*(.500001*scale)
    x0=np.floor(x).astype(np.int32);y0=np.floor(y).astype(np.int32)
    buffer=np.full(n*n,1.e5,np.float32)
    owner=np.full(n*n,-1,np.int32)
    side=np.zeros(n*n,bool)
    for i in (0,1):
        xx=x0+i
        dx=xx-x
        left=np.abs(dx)<=dims[:,0]
        for j in (0,1):
            yy=y0+j
            dy=yy-y
            idx=np.flatnonzero(left&(np.abs(dy)<=dims[:,1]))
            if not len(idx):continue
            m=basis[idx]
            offset=(dx[idx,None]*m[:,0]+dy[idx,None]*m[:,1])/scale
            speed=m[:,2]
            # Parametric interval along the ray where all three slabs overlap.
            inv=np.reciprocal(np.where(abs(speed)>1.e-7,speed,1.e-7))
            midpoint=-offset*inv
            radius=abs(inv)*.50001
            entry=midpoint-radius
            a,b,c=entry.T
            lo=np.maximum(np.maximum(a,b),c)
            a,b,c=(midpoint+radius).T
            keep=(lo<=np.minimum(np.minimum(a,b),c)+1.e-5)
            use=idx[keep]
            z=depth[use]+lo[keep]
            addr=(yy[use]+n//2)*n+xx[use]+n//2
            np.minimum.at(buffer,addr,z)
            win=z<=buffer[addr]+.000004
            dst=addr[win]
            owner[dst]=use[win]
            side[dst]=(entry[:,0]>=lo-1.e-5)[keep][win]
    return buffer,owner,side,(scale,drift)

def eyes(basis,centre,framing):
    # Recover the yaw about the head, independent of nod and bank. The 2D
    # stencil rotates with the eye line and is clipped to visible head cells.
    a=math.atan2(float(basis[2,0]),float(basis[2,1]))
    axis=basis[:2]@np.array((math.cos(a),-math.sin(a),0),np.float32)
    s,offset=framing
    return math.degrees(a),np.asarray(centre[:2])*s+offset,axis,s

def connected(mask):
    """A connected line of length >=4 always has four samples in a 7 x 7 box."""
    b=np.pad(mask,((4,3),(4,3))).cumsum(0,dtype=np.int32).cumsum(1,dtype=np.int32)
    mass=b[7:,7:]-b[:-7,7:]-b[7:,:-7]+b[:-7,:-7]
    return mask&(mass>=4)

