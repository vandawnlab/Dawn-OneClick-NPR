# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in per-viewport projection. The ordinary scene remains untouched."""
from functools import lru_cache
import bpy,math
import numpy as np
from mathutils import Vector
from . import minifile, minipixels as mp, voxelmesh as vm, voxelstage as vs
from bpy.app.handlers import persistent
PAYLOAD='_di_voxel_data'
@lru_cache(maxsize=4)
def payload(value):
    return minifile.decode(value)

def root_of(ob):
    while ob is not None:
        if ob.type=='EMPTY' and ob.get('_di_voxel')=='Dawn Ink 1' and PAYLOAD in ob:return ob
        ob=ob.parent
    return None

def spawn(sc,pkg,name,where=(0.,0.,0.),length=1.55,slot=None):
    text=minifile.encode(pkg)
    pkg=payload(text)
    meta=pkg[0]
    unit=length/(meta['grid']-meta['bottom']*2)
    clouds,table,moods,sides=minifile.pieces(pkg)
    group=bpy.data.collections.new(name+' · 立体像素')
    (slot or sc.collection).children.link(group)
    try:
        lookup=None
        if meta.get('directional'):
            from . import aishader
            lookup=aishader.bake(pkg,name)
        root,items=vm.make(name,clouds,table,group,unit,moods,meta['pivots'],sides,lookup is not None,lookup)
        root[PAYLOAD]=text
        root['_di_cut']=meta['kind']
        if meta.get('directional'):root['_di_grid_method']='AI_TURNAROUND_V1'
        if meta.get('shape'):root['_di_grid_method']='SURFACE_GRID_V1'
        root['_di_grid_size']=meta['grid']
        root.location=where
    except Exception:
        for o in list(group.objects):bpy.data.objects.remove(o,do_unlink=True)
        bpy.data.collections.remove(group)
        raise
    return root,items

def readpose(root,meta,depsgraph=None):
    items=vs.parts(root)
    unit=root['_di_voxel_unit']
    poses={};mood=0;still=True
    bound=bool(root.get('_di_bound'))
    if bound:
        if depsgraph is None:depsgraph=bpy.context.evaluated_depsgraph_get()
        inverse=root.evaluated_get(depsgraph).matrix_world.inverted_safe()
    for key,pivot in meta['pivots'].items():
        ob=items.get(key)
        if not ob:
            poses[key]=((0.,0.,0.),(0.,0.,0.));continue
        if bound:
            ob=ob.evaluated_get(depsgraph)
            basis=inverse@ob.matrix_world
        else:basis=ob.matrix_basis
        if key=='head':mood=int(round(ob.get('di_expression',0)))
        move=[float(basis.translation[j])/unit-pivot[j]-(.5 if j==2 else 0.) for j in range(3)]
        eul=tuple(basis.to_euler('XYZ'))
        if any(abs(t)>1.e-4 for t in (*move,*eul)):still=False
        poses[key]=(eul,move)
    return max(0,min(mood,4)),None if still else poses

def themed(root,yaw=0.,pitch=0.,mood=None,pose=None):
    pack=payload(root[PAYLOAD]);meta=pack[0]
    if mood is None:mood,pose=readpose(root,meta)
    return mp.project(pack,yaw,pitch,mood,pose,ink=meta.get('ink',False),internal=False)

def angles(rv,root):
    q=root.matrix_world.to_quaternion().inverted()@rv.view_rotation
    vec=q@Vector((0.,0.,1.))
    return math.degrees(math.atan2(-vec.x,-vec.y)),max(-45.,min(45.,math.degrees(math.asin(max(-1.,min(1.,vec.z))))))

handler=None
windows={}
failed=set()
def is_on(area):
    return bool(area) and area.as_pointer() in windows

def same_batch(root,layer):
    token=root.get('_di_grid_batch')
    if not token:return [root]
    keys=('CAMPUS','PUFF','DETAIL')
    siblings={}
    for o in layer.objects:
        if o.type=='EMPTY' and o.get('_di_grid_batch')==token and root_of(o) and o.visible_get(view_layer=layer):
            siblings[o.get('_di_cut')]=o
    siblings[root.get('_di_cut')]=root
    return [siblings[k] for k in keys if k in siblings]

def paint(image,width,height,full,left=0,group=False,back=None):
    import gpu
    from gpu_extras.batch import batch_for_shader
    N=len(image);k=max(1,int(min(width*.94,height*.91)//N)) if full else max(1,int(max(110,min(375,width*.43,height*.52))//N))
    if group:k=max(1,int(min(width-3,height*.80)//N))
    if full and width<N:k=max(1,width-2)/N
    xoff=left+((width-N*k)//2 if full else 15)
    yoff=(height-N*k)//2 if full else 20
    yy,xx=np.where(image[:,:,3]>0)
    cx=xx*k+xoff;cy=yy*k+yoff
    vec=np.stack([cx,cy],axis=1)[:,None,:]+np.array([[[0,0],[k,0],[k,k],[0,k]]])
    palette=image[yy,xx].astype(np.float32)/255.
    # Screen-space shader expects display-referred values in POST_PIXEL.
    bounds=[left,0,left+width,height] if full else [xoff-7,yoff-7,xoff+N*k+7,yoff+N*k+7]
    if back is not None:bounds=[back[0],0,back[1],height]
    l,b,r,t=bounds
    verts=np.concatenate([np.array([[l,b],[r,b],[r,t],[l,t]]),vec.reshape(-1,2)]).astype(np.float32)
    color=np.repeat(np.vstack(([.984,.977,.949,1.],palette)).astype(np.float32),4,axis=0)
    tri=np.arange(0,len(verts),4,dtype=np.int32)[:,None]+np.array([[0,1,2,0,2,3]],np.int32)
    shader=gpu.shader.from_builtin('FLAT_COLOR')
    batch=batch_for_shader(shader,'TRIS',{'pos':verts,'color':color},indices=tri.reshape(-1,3))
    shader.bind()
    batch.draw(shader)

def free_width(a,r):
    # Overlay regions can occupy a large part of WINDOW on a small laptop.
    # Subtract only the intersecting portion so non-overlap layouts work too.
    left,right=0,r.width
    for panel in a.regions:
        if panel.type not in {'TOOLS','UI'} or panel.width<4:continue
        if not getattr(a.spaces.active,'show_region_ui' if panel.type=='UI' else 'show_region_toolbar',False):continue
        x=panel.x-r.x
        end=x+panel.width
        if x>=r.width or end<=0:continue
        if panel.type=='UI':right=min(right,x)
        else:left=max(left,end)
    return (left,right) if right-left>=48 else (0,r.width)

def draw():
    C=bpy.context
    if not C.area or not C.region_data:return
    ptr=C.area.as_pointer()
    if ptr not in windows or ptr in failed:return
    try:
        full=windows[ptr]
        root=root_of(C.active_object)
        if not root or not root.visible_get(view_layer=C.view_layer):return
        yaw,pitch=angles(C.region_data,root)
        w=C.region.width;h=C.region.height
        start,end=free_width(C.area,C.region)
        if full=='TRIO':
            items=same_batch(root,C.view_layer)
            for i,ob in enumerate(items):
                # One view rotation shared by the entire batch.
                l=start+i*(end-start)//len(items);r=start+(i+1)*(end-start)//len(items)
                paint(themed(ob,yaw,pitch),r-l,h,True,l,True,(l if i else 0,r if i<len(items)-1 else w))
        elif full:paint(themed(root,yaw,pitch),end-start,h,True,start,False,(0,w))
        else:paint(themed(root,yaw,pitch),w,h,False)
    except Exception:
        failed.add(ptr)
        import traceback;traceback.print_exc()

def redraw():
    if not bpy.context.window_manager:return
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type=='VIEW_3D':area.tag_redraw()
@persistent
def clear(*args):
    global handler
    if handler is not None:
        try:bpy.types.SpaceView3D.draw_handler_remove(handler,'WINDOW')
        except (ValueError,ReferenceError,RuntimeError):pass
        handler=None
    windows.clear();failed.clear();payload.cache_clear()
    if clear in bpy.app.handlers.load_pre:bpy.app.handlers.load_pre.remove(clear)
    if not args:redraw()

def show(area,full=False):
    global handler
    if not area or area.type!='VIEW_3D':raise ValueError('请在三维视图内打开')
    key=area.as_pointer()
    if key in windows and windows[key]==full:
        windows.pop(key)
        if not windows:clear()
    else:
        if handler is None:
            handler=bpy.types.SpaceView3D.draw_handler_add(draw,(),'WINDOW','POST_PIXEL')
        windows[key]=full;failed.discard(key)
        if clear not in bpy.app.handlers.load_pre:bpy.app.handlers.load_pre.append(clear)
    area.tag_redraw()
