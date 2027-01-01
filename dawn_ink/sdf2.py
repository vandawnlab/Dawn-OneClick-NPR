# SPDX-License-Identifier: GPL-3.0-or-later
"""Character-specific angular visibility atlas. All geometry is read-only.

R/G store the last lit threshold for a light arriving from -X/+X in the
tracked face frame. B shows measured depth for diagnosis, never albedo.
Brushes are sparse operations in the same normalized space, replayed over a
new fit. Blender needs neither Python handlers nor external files at render.
"""
import bpy
import hashlib
import json
import numpy as np
from . import facefit, normals

SCHEMA='di05.f5'
N=facefit.SIDE
MAX_STROKES=16000
# Library and re-fit overrides only live during a single synchronous conversion.
overrides={}

def surface(ob,info,n=128):
    """Rasterize the nearest face fragment in an orthographic head camera."""
    verts=info['geometry']
    remap=np.full(len(ob.data.vertices),-1,dtype=np.int32)
    remap[info['indices']]=np.arange(len(verts),dtype=np.int32)
    faces=ob.data.loop_triangles
    ids=np.empty(len(faces),np.int32)
    xyz=np.empty(len(faces)*3,np.int32)
    faces.foreach_get('material_index',ids)
    faces.foreach_get('vertices',xyz)
    tris=xyz.reshape(-1,3)[ids==info['slot']]
    vertices=verts[remap[tris]]
    depth=np.full((n,n),-np.inf,dtype=np.float32)
    axis=(np.arange(n,dtype=np.float32)+.5)/n
    # Expand boxes in bounded slabs. The depth test is order independent,
    # including for intersecting features and overlapping UV islands.
    start=np.maximum((vertices[:,:,:2].min(axis=1)*n-.5).astype(np.int32),0)
    end=np.minimum((vertices[:,:,:2].max(axis=1)*n+1).astype(np.int32),n)
    widths,heights=np.maximum(end-start,0).T
    area=widths.astype(np.int64)*heights
    a=vertices[:,0];u=vertices[:,1]-a;v=vertices[:,2]-a
    det=u[:,0]*v[:,1]-v[:,0]*u[:,1]
    area[abs(det)<1.e-10]=0
    stops=np.cumsum(area)
    if len(stops):
        first=0
        while first<len(stops):
            offset=stops[first-1] if first else 0
            last=max(first+1,int(stops.searchsorted(offset+245760,side='right')))
            tri=np.repeat(np.arange(first,last,dtype=np.int32),area[first:last])
            first=last
            if not len(tri):continue
            local=np.arange(len(tri))+offset-(stops[tri]-area[tri])
            x=start[tri,0]+local%widths[tri];y=start[tri,1]+local//widths[tri]
            dx=axis[x]-a[tri,0];dy=axis[y]-a[tri,1]
            r=(dx*v[tri,1]-dy*v[tri,0])/det[tri]
            t=(dy*u[tri,0]-dx*u[tri,1])/det[tri]
            valid=(r>=-1.e-5)&(t>=-1.e-5)&((r+t)<=1.00001)
            z=a[tri,2]+r*u[tri,2]+t*v[tri,2]
            np.maximum.at(depth,(y[valid],x[valid]),z[valid])
    # Close socket and lip holes first. No detail from a pupil or eyelash is used.
    good=np.isfinite(depth)
    if not good.any():return np.zeros_like(depth)
    for j in np.where(good.any(axis=1))[0]:
        depth[j]=np.interp(axis,axis[good[j]],depth[j,good[j]])
    rows=good.any(axis=1)
    for j in range(n):
        depth[:,j]=np.interp(axis,axis[rows],depth[rows,j])
    def blur(field,sigma):
        r=int(np.ceil(3*sigma))
        k=np.exp(-.5*(np.arange(-r,r+1,dtype=np.float32)/sigma)**2)
        k/=k.sum()
        for _ in range(2):
            padded=np.pad(field,((0,0),(r,r)),mode='edge')
            field=np.array([np.convolve(row,k,mode='valid') for row in padded]).T
        return field
    # Reject recessed geometry (inside the mouth) using a smooth local envelope.
    base=blur(depth,5.5)
    return blur(np.clip(depth,base-.034,base+.047),2.7)

def resize(field,n=N):
    a=(np.arange(len(field),dtype=np.float32)+.5)/len(field)
    b=(np.arange(n,dtype=np.float32)+.5)/n
    for _ in range(2):
        field=np.array([np.interp(b,a,row) for row in field],dtype=np.float32).T
    return field

def bake(info,depth,steps,shape):
    # Horizontal horizon from each side: a light with a lower slope is blocked
    # by a closer cheek/nose. The soft envelope prevents faceted eye sockets.
    n=len(depth)
    center=facefit.distance_field(info['pts'],n)
    x=((np.arange(n,dtype=np.float32)+.5)/n)[None,:]
    y=x.T
    height=info['ny']
    nose=np.exp(-((y-height)/.079)**2-((x-info['nx'])/.104)**2)
    eye=np.exp(-((y-info['eye_y'])/.103)**2)
    grad=np.gradient(depth,axis=1)*n
    pixels=np.ones((N,N,4),dtype=np.float32)
    exact=facefit.distance_field(info['pts'])
    lip=np.exp(-((y-info['mouth'])/.105)**2-((x-.5)/.195)**2)
    trend=(np.arange(N,dtype=np.float32)+.5)[None,:]*(.59/N)
    pixels[:,:,2]=resize(np.clip((depth-depth.min())/max(.001,float(np.ptp(depth))),0.,1.))
    for channel,sign in enumerate((-1,1)):
        horizon=np.full_like(depth,-5.)
        for delta in range(2,n):
            a,b=(slice(delta,None),slice(None,-delta)) if sign<0 else (slice(None,-delta),slice(delta,None))
            # A finite source softens very near occluders.
            slope=(depth[:,b]-depth[:,a]-.003)*(n/delta)
            np.maximum(horizon[:,a],slope,out=horizon[:,a])
        artist=center if sign<0 else center[:,::-1]
        facing=np.arctan(sign*grad)
        horizon=np.arctan(horizon)
        anchor=artist+sign*float(.5-info['nx'])*nose
        freedom=shape*(.325-.14*eye+.093*nose)*(1.-.54*lip)
        # Each direction uses a separate virtual light sweep. Integrating the
        # fractional zero-crossing retains smooth, sub-step animation at runtime.
        covered=np.zeros_like(anchor)
        prev=None
        for i in range(steps):
            theta=i*np.pi/(steps-1)
            edge=theta*(1.12/np.pi)-.06
            incidence=np.cos(theta+facing)
            occlusion=np.minimum(0.,np.cos(theta+horizon))
            real=np.clip(incidence+.39*occlusion,-1.,1.)*.354
            ideal=anchor-edge
            # Keep a single art-directed clear terminator even on coarse PMX.
            d=ideal+freedom*np.clip(real-ideal,-.21,.21)*np.sin(theta)**.72
            if prev is not None:
                piece=np.where(d>0,1.,np.where(prev<=0,0.,prev/np.maximum(prev-d,1.e-6)))
                covered+=piece
            prev=d
        distance=np.clip(covered*(1.12/(steps-1))-.06,0.,1.)
        # Preserve the high-resolution analytic contour at the nose.
        residual=distance-artist
        if sign>0:residual=residual[:,::-1]
        kernel=np.exp(-.5*(np.arange(-6,7,dtype=np.float32)/1.9)**2)
        kernel/=kernel.sum()
        for _ in range(2):
            padded=np.pad(residual,((0,0),(6,6)),mode='edge')
            residual=np.array([np.convolve(row,kernel,mode='valid') for row in padded]).T
        # Project a noisy interval to a monotone field with a minimum slope.
        # This eliminates small isolated openings and plateaus at oblique
        # angles. Only the automatic layer is constrained, never brush strokes.
        raw=exact+resize(residual)+trend
        lo=np.minimum.accumulate(raw,axis=1)
        hi=np.maximum.accumulate(raw[:,::-1],axis=1)[:,::-1]
        mono=np.clip(.5*(lo+hi)-trend,0.,1.)
        pixels[:,:,channel]=mono if sign<0 else mono[:,::-1]
    return pixels

def strokes(image):
    if not image or not image.get('_di_dual'):return []
    return checked(json.loads(image.get('_di_strokes','[]')))

def checked(ops):
    if not isinstance(ops,list) or len(ops)>MAX_STROKES:raise ValueError('笔触记录过长')
    for row in ops:
        if (not isinstance(row,list) or len(row)!=6 or row[2] not in {'R','G','BOTH'}
                or not all(isinstance(row[i],(float,int)) and np.isfinite(row[i]) for i in (0,1,3,4,5))
                or not 0<=row[0]<=1 or not 0<=row[1]<=1 or not .001<=row[3]<=.5
                or not -.4<=row[4]<=.4):raise ValueError('笔触格式错误')
    return ops

def stamp(dst,base,row):
    u,v,mode,radius,delta,erase=row
    n=len(dst)
    x,y=u*n-.5,v*n-.5
    r=max(radius*n,.5)
    i,j=max(0,int(x-r)),max(0,int(y-r))
    endx,endy=min(n,int(x+r)+2),min(n,int(y+r)+2)
    k=np.maximum(0.,1.-((np.arange(i,endx)[None,:]-x)**2+(np.arange(j,endy)[:,None]-y)**2)/(r*r))
    mask=(k*k*(3.-2.*k)).astype(np.float32)
    for channel in ({'R':(0,),'G':(1,),'BOTH':(0,1)}[mode]):
        view=dst[j:endy,i:endx,channel]
        if erase:
            view+=mask*(base[j:endy,i:endx,channel]-view)
        else:
            np.clip(view+mask*delta,0.,1.,out=view)

def pixels(image):
    dst=np.empty((image.size[1],image.size[0],4),dtype=np.float32)
    image.pixels.foreach_get(dst.ravel())
    return dst

def encode_png(buf):
    """Sixteen-bit linear RGB, bottom-up floats to top-down PNG, no display LUT."""
    import struct,zlib
    def chunk(tag,data):
        return (struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data)&0xffffffff))
    rgb=np.rint(np.clip(buf[::-1,:,:3],0.,1.)*65535.).astype('>u2')
    h,w=rgb.shape[:2]
    data=b''.join(b'\0'+row.tobytes() for row in rgb)
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,16,2,0,0,0))+
            chunk(b'IDAT',zlib.compress(data,3))+chunk(b'IEND',b''))

def packed(name,buf):
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory(prefix='DI-RG-') as td:
        path=Path(td)/'SDF-RG.png'
        path.write_bytes(encode_png(buf))
        image=bpy.data.images.load(str(path),check_existing=False)
        try:
            image.name=name
            image.colorspace_settings.name='Non-Color'
            image.pack()
            if tuple(image.size)!=(N,N) or not image.packed_file:raise ValueError('无法写入 16 位距离场')
        except Exception:
            bpy.data.images.remove(image)
            raise
    return image

def new_image(name,buf):
    img=bpy.data.images.new(name,width=N,height=N,alpha=False,float_buffer=True)
    try:
        img.colorspace_settings.name='Non-Color'
        img.pixels.foreach_set(np.ascontiguousarray(buf).ravel())
        img.update()
        return img
    except Exception:
        bpy.data.images.remove(img)
        raise

def lookup(key):
    return next((im for im in bpy.data.images if not im.library and im.get('_di_fit')==key
            and im.get('_di_dual') and tuple(im.size)==(N,N) and im.packed_file and
            im.colorspace_settings.name=='Non-Color' and not im.is_dirty),None)

def finish(base,ops,buf=None):
    if not ops:return base
    data=json.dumps(ops,separators=(',',':'))
    key=hashlib.sha256((base['_di_fit']+data).encode()).hexdigest()[:16]
    cached=lookup(key)
    if cached:return cached
    if buf is None:
        ref=pixels(base)
        buf=ref.copy()
        for row in ops:stamp(buf,ref,row)
    img=packed('DI · 修订 '+key[:6],buf)
    try:
        for k in base.keys():
            if k.startswith('_di_'):img[k]=base[k]
        img['_di_base']=base
        img['_di_fit']=key
        img['_di_strokes']=data
        return img
    except Exception:
        bpy.data.images.remove(img)
        raise

def generate(ob,info,s):
    steps=int(s.sdf_steps)
    strength=round(float(s.sdf_shape),5)
    h=hashlib.sha256(repr((SCHEMA,info['signature'],s.sdf_front,steps,strength)).encode())
    h.update(np.round(info['geometry'],5).astype('<f4').tobytes())
    h.update(np.array([v.vertices[:] for v in ob.data.loop_triangles if v.material_index==info['slot']],dtype='<u4').tobytes())
    key=h.hexdigest()[:16]
    mod=normals.modifier(ob)
    last=mod.node_group.get('_di_sdf_image') if mod else None
    ops=overrides.get(ob)
    if ops is None:ops=strokes(last)
    base=lookup(key)
    if not base:
        data=bake(info,surface(ob,info),steps,strength)
        base=packed('DI · SDF2 '+key[:5]+' · '+info['name'][:16],data)
        try:
            for prop,value in {'fit':key,'fit_schema':SCHEMA,'dual':True,'steps':steps,'shape':strength,
                    'nose_y':info['ny'],'eyes_y':info['eye_y'],'jaw':info['jaw']}.items():
                base['_di_'+prop]=value
        except Exception:
            bpy.data.images.remove(base)
            raise
    img=finish(base,ops)
    info['signature']=img['_di_fit']
    return img
