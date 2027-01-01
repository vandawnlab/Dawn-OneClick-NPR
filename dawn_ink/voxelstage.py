# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional per-character display stand and two short, editable actions."""
import bpy,math
from . import voxelart as va,voxelmesh as vm

def stand(root,group,palette,accent=None):
    scale=root['_di_voxel_unit']
    tint=accent or palette['c3']
    p=va.Clay()
    table=dict(platform='d9e2eb',rim=va.tint(tint,'ffffff',.43),flank='4e516b',base='363950',
        strip=tint,metal='f9eeda',pin='fff7d3',near='9ca7bf',penumbra='bdc9da',core='80869d')
    for z,r,k in [(-5,14.6,'base'),(-4,16.5,'flank'),(-3,16.7,'strip'),(-2,16.7,'flank'),(-1,16.6,'rim'),(-1,14.63,'platform')]:
        p.oval(0,0,z,r,r,k,2.)
    p.oval(0,0,-1,9.51,5.14,'penumbra',2.)
    p.oval(0,-.5,-1,6.87,4.24,'near',2.)
    for s in (-1,1):
        p.oval(s*3,-.8,-1,2.81,3.61,'core',2.6)
    for k in range(4):
        for j in range(-1,2):
            x,y=[(j,15),(-15,j),(j,-15),(15,j)][k]
            p.v(x,y,-1,'metal')
        x,y=[(0,14),(-14,0),(0,-14),(14,0)][k]
        p.v(x,y,-1,'pin')
    p.box(-2,2,-16,-16,-4,-3,'base')
    p.box(-1,1,-16,-16,-3,-3,'pin')
    vs,fs,col=vm.surface(p.p,table,(0.,0.,-.5),scale)
    mesh=bpy.data.meshes.new(root.name+' · 地台')
    mesh.from_pydata(vs,[],fs);mesh.update()
    attr=mesh.color_attributes.new(name=vm.COLOR,type='BYTE_COLOR',domain='CORNER')
    attr.data.foreach_set('color',col.ravel())
    mesh.materials.append(vm.fabric(root.name+' · 地台'))
    ob=bpy.data.objects.new(mesh.name,mesh);ob.parent=root;group.objects.link(ob)
    ob['_di_grid_part']='base'
    return ob

def parts(root):
    seq=root.children_recursive if root.get('_di_bound') else root.children
    return {o.get('_di_grid_part'):o for o in seq if o.get('_di_grid_part')}

def bind(root,action='STILL',start=1,frames=60):
    if root.get('_di_bound'):raise ValueError('已绑定原动作。两步预设仅用于未绑定的小人。')
    children=parts(root)
    amount=root['_di_voxel_unit']
    if not children:raise ValueError('小人的子网格已被移除')
    if any(ob.animation_data and (ob.animation_data.action or ob.animation_data.nla_tracks or ob.animation_data.drivers)
           for ob in children.values() if ob.get('_di_grid_part')!='base'):
        raise ValueError('子网格已有动画，请新建一个小人再试')
    walking=action=='WALK'
    steps=round(frames/3) if walking else 0
    entry={k:(m.location.copy(),m.rotation_euler.copy())for k,m in children.items()}
    created=[]
    try:
        for j in range(steps+1):
            f=start+round(frames*j/(steps or 1))
            from . import minipixels
            values={key:(offset,rot) for key,(rot,offset) in minipixels.animate(root.get('_di_cut','CAMPUS'),2*math.tau*j/(steps or 1),float(walking)).items()}
            for k,ob in children.items():
                if k in values:move,rot=values[k]
                else:
                    # Reopened .ink archives contain the additional elbow,
                    # wrist, knee and ankle segments but never the source armature.
                    if k[:-1] not in {'fore','hand','shin','shoe'}:continue
                    from mathutils import Euler,Vector
                    lead=('arm'if k[:-1] in {'fore','hand'}else'foot')+k[-1]
                    move,rot=values[lead]
                    delta=Vector(ob['_di_pin'])-Vector(children[lead]['_di_pin'])
                    move=Vector(move)+Euler(rot).to_matrix()@delta-delta
                ob.rotation_euler=rot
                ob.location=tuple((p+inc+(.5 if a==2 else 0.))*amount for a,(p,inc) in enumerate(zip(ob.get('_di_pin',va.PIVOTS.get(k)),move)))
                if walking:
                    if not ob.keyframe_insert(data_path='location',frame=f,group='行走') or not ob.keyframe_insert(data_path='rotation_euler',frame=f,group='行走'):
                        raise RuntimeError('关键帧写入失败')
                    if not j:
                        act=ob.animation_data.action
                        act.name=ob.name+' · 两步'
                        act['_di_grid_take']=1
                        created.append((ob,act))
        if walking:
            for ob,act in created:
                for layer in act.layers:
                    for strip in layer.strips:
                        for bag in strip.channelbags:
                            for fc in bag.fcurves:
                                for k in fc.keyframe_points:k.interpolation='BEZIER'
                                fc.modifiers.new('CYCLES')
            root['_di_voxel_frames']=frames
    except Exception:
        for ob,aa in created:
            ob.animation_data_clear()
            if not aa.users:bpy.data.actions.remove(aa)
        for k,ob in children.items():ob.location,ob.rotation_euler=entry[k]
        raise
    return len(created)

def release(root):
    items=[child for label,child in parts(root).items() if label!='base']
    for ob in items:
        ad=ob.animation_data
        if ad and (ad.nla_tracks or ad.drivers or (ad.action and not ad.action.get('_di_grid_take'))):
            raise ValueError('检测到其他动画，已保留所有动作')
    for ob in items:
        ad=ob.animation_data
        if ad and ad.action:
            act=ad.action
            ad.action=None
            if not act.users:bpy.data.actions.remove(act)
    if '_di_voxel_frames' in root:del root['_di_voxel_frames']
    bind(root)
