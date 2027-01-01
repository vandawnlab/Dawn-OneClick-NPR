# SPDX-License-Identifier: GPL-3.0-or-later
"""Live, proportion-aware rigid miniatures. Native armature + bone constraints.
The source remains untouched. Pose-space rotations include evaluated IK, not
merely the local Euler curves from an imported action. No frame callbacks.
"""
import bpy,math,re,unicodedata
import numpy as np
from mathutils import Vector,Matrix,Quaternion
from . import assembly,expressions,timelink
AXES={'hips':('下半身','腰','hips','pelvis','下半身1','spine_base'),
      'body':('上半身2','上半身２','上半身','chest','spine2','spine_03','spine.003','spine1','spine'),
      'head':('頭','头','head','頭部','首','neck')}
LIMBS={'arm':('腕','上腕','upperarm','arm','上臂'),
       'fore':('ひじ','肘','forearm','lowerarm','前臂','elbow'),
       'hand':('手首','hand','腕关节','wrist','手腕'),
       'foot':('足','thigh','upleg','upperleg','大腿'),
       'shin':('ひざ','膝','knee','leg','lowerleg','shin','calf','小腿'),
       'shoe':('足首','foot','ankle','脚踝')}
PARENT={'body':'hips','head':'body','trail':'hips'}
for s in 'LR':
    for key,base in [('arm','body'),('fore','arm'+s),('hand','fore'+s),
                     ('foot','hips'),('shin','foot'+s),('shoe','shin'+s)]:
        PARENT[key+s]=base
BOUND='_di_bound'
BINDER='_di_grid_rig'
def norm(label):
    k=unicodedata.normalize('NFKC',label).casefold().split(':')[-1]
    return re.sub('[. _-]+','',k.removeprefix('def-'))
def identify(organ):
    if not organ or organ.type!='ARMATURE':return {}
    table={norm(b.name):b for b in organ.data.bones}
    def choose(names):
        return next((table[norm(name)] for name in names if norm(name)in table),None)
    out={k:choose(v) for k,v in AXES.items()}
    # Internal L/R is *screen* left/right from the -Y front. Determine
    # handedness from rest space instead of guessing from a bone's spelling.
    for label,aliases in LIMBS.items():
        pair=[]
        for suffix,word,cjk in [('L','left','左'),('R','right','右')]:
            entries=[v for a in aliases for v in (cjk+a,a+'.'+suffix,word+a,a+word,suffix+'_'+a,a+cjk)]
            b=choose(entries)
            if b is not None:pair.append(b)
        if len(pair)==2 and pair[0]!=pair[1]:
            pair.sort(key=lambda b:b.head_local.x)
            for j,lr in enumerate('LR'):out[label+lr]=pair[j]
    return {k:v.name for k,v in out.items()if v}
def identify_gaps(mapping):
    names={'hips':'骨盆','body':'上身','head':'头','arm':'上臂','fore':'前臂','hand':'手腕','foot':'大腿','shin':'膝','shoe':'脚踝'}
    return [names[k] for k in names if (k in AXES and k not in mapping) or
            (k in LIMBS and not all(k+s in mapping for s in 'LR'))]
def candidate(parts):
    rigs={assembly.armature(o)for o in parts}
    rigs.discard(None)
    if len(rigs)!=1:return None,{}
    arm=next(iter(rigs))
    names=identify(arm)
    return arm,names
def joint(points,z,sign,lim=.9):
    d=abs(points[:,2]-z)
    q=points[d<=max(lim,float(d.min())+.01)]
    # Exclude costume outliers from the limb axis. Median retains a boot's
    # shape even if its toe is much longer than the calf.
    xy=np.median(q[:,:2],axis=0)
    return [float(np.round(xy[0],3)),float(np.round(xy[1],3)),float(np.round(z,3))]
def articulate(pkg):
    """Split on anatomical stations. Keep geometry, normal variants, side and AI palettes aligned."""
    base,parts,colors,index=pkg
    if base.get('articulated')or base.get('shape'):return pkg
    meta=base.copy()
    pins={k:list(p)for k,p in base['pivots'].items()}
    extra={k:base[k].copy()for k in ('facets','obliques','directional')if base.get(k)}
    out=dict(parts)
    for label in ('body','head','armL','armR','footL','footR'):
        if label not in parts or not len(parts[label][0]):return pkg
    for leg in (False,True):
        for side,sign in [('L',-1),('R',1)]:
            key=('foot'if leg else 'arm')+side
            a,b=(('shin','shoe') if leg else ('fore','hand'))
            points,table=parts[key]
            top=float(pins[key][2])
            bottom=float(np.quantile(points[:,2],.006))
            span=top-bottom
            if span<3.5 or len(points)<12:return pkg
            z1=float(round(top-span*(.453 if leg else .395)))-.01
            z2=float(round(bottom+span*(.112 if leg else .225)))+.01
            z2=max(bottom+.51,min(z1-1.01,z2))
            if z1<=z2 or z1>top-.25:return pkg
            q1=joint(points,z1,sign);q2=joint(points,z2,sign)
            if leg:
                # Place knees on the centreline and ankles behind the toe cap.
                hp=pins[key]
                q1[0]=.70*q1[0]+.30*hp[0]
                q2[0]=.80*q2[0]+.20*hp[0]
                q2[1]=.35*q2[1]+.65*q1[1]
            pins[a+side]=q1;pins[b+side]=q2
            z=points[:,2]
            # Share a thin ring at both hinges. This also caps the visible
            # outside of an elbow when a forearm rotates by 90 degrees.
            radius=max(1.05,min(1.8,span*.094))
            sel1=(z>=z1-.15)
            sel2=(z<=z1+.2)&(z>=z2-.2)
            sel3=(z<=z2+.2)
            for sel,pivot in ((sel1,q1),(sel2,q1),(sel2,q2),(sel3,q2)):
                sel|=np.sum((points-np.asarray(pivot))**2,axis=1)<=radius**2
            if not (sel1.any() and sel2.any() and sel3.any()):return pkg
            for dst,sel in [(key,sel1),(a+side,sel2),(b+side,sel3)]:
                out[dst]=(points[sel].copy(),table[:,sel].copy())
                for channel,values in extra.items():
                    if key in base[channel]:values[dst]=base[channel][key][...,sel].copy()
    meta.update(pivots=pins,articulated=True,**extra)
    return meta,out,colors,index

def link_expression(head,parts):
    if not head or 'di_expression'not in head:return
    candidates=[]
    for ob in parts:
        keys=expressions.source(ob)
        if keys:
            channels=expressions.recognized(ob)
            if channels:candidates.append((len(channels),keys,channels))
    if not candidates:return
    _,keys,channels=max(candidates,key=lambda v:v[0])
    groups={}
    for b,key in channels:
        if key in ('BLINK','WINK','JOY','SMILE','OPEN','LAUGH','ROUND'):
            groups.setdefault(key,[]).append(b)
    if not groups:return
    f=head.driver_add('["di_expression"]')
    d=f.driver;d.type='SCRIPTED'
    def value(labels,n):
        terms=[]
        for label in labels:
            for b in groups.get(label,[])[:n]:
                name='v%d'%len(d.variables)
                timelink.read_target(d,keys,b.path_from_id('value'),name)
                terms.append(name)
        return 'max(0,'+','.join(terms)+')' if terms else '0'
    blink=value(['BLINK'],2)
    wink=groups.get('WINK',[])[:2]
    wl=[]
    for b in wink:
        name='v%d'%len(d.variables)
        timelink.read_target(d,keys,b.path_from_id('value'),name);wl.append(name)
    l,r=(wl+['0','0'])[:2]
    smile=value(['SMILE','JOY','LAUGH'],2)
    mouth=value(['OPEN','ROUND'],3)
    d.expression=f'3 if max({blink},min({l},{r}))>0.52 else (1 if max({l},{r})>0.60 else (4 if {mouth}>0.32 else (2 if {smile}>0.42 else 0)))'
    head['_di_mood_source']=keys

def spin(pb,source,bone):
    c=pb.constraints.new('COPY_ROTATION')
    c.name='Dawn · 跟随已求解姿态'
    c.target=source;c.subtarget=bone
    c.owner_space='POSE';c.target_space='POSE'
    c.mix_mode='REPLACE'
    return c
def locate(pb,source,bone,joint,scale):
    c=pb.constraints.new('TRANSFORM')
    c.name='Dawn · 身高比例与重心'
    c.target=source;c.subtarget=bone
    c.map_from='LOCATION';c.map_to='LOCATION';c.use_motion_extrapolate=True
    c.owner_space='POSE';c.target_space='POSE';c.mix_mode='REPLACE'
    at=source.data.bones[bone].head_local
    for j,axis in enumerate('xyz'):
        setattr(c,'from_min_'+axis,at[j]);setattr(c,'from_max_'+axis,at[j]+1.)
        setattr(c,'to_min_'+axis,joint[j]);setattr(c,'to_max_'+axis,joint[j]+scale)
    return c

def attach(C,dest,root,items,meta,source,names,parts):
    """Parent each rigid piece to its own pose bone with a rest-space inverse."""
    if not source or identify_gaps(names) or not meta.get('articulated'):return None
    if not C.window or C.mode!='OBJECT':raise ValueError('像素自动绑定需要物体模式')
    prev=C.scene
    prevlayer=C.view_layer
    folder=root.users_collection[0]
    unit=float(root['_di_voxel_unit'])
    def pin(v):return (Vector(v)+Vector((0,0,.5)))*unit
    joints={k:pin(v)for k,v in meta['pivots'].items()if k in items}
    joints['hips']=joints['body'].copy()
    srcbones=source.data.bones
    floor=sum(srcbones[names['foot'+s]].head_local.z for s in 'LR')*.5
    shoe=sum(srcbones[names['shoe'+s]].head_local.z for s in 'LR')*.5
    if floor-shoe<1.e-5:return None
    mapping=dict(names)
    mapping['trail']=names['hips']
    edges={'arm':'fore','fore':'hand','foot':'shin','shin':'shoe'}
    # Calibrate rest-space axes before creating the bones. Every limb has its
    # own proportions. Avoid copying local Euler angles across unlike rests.
    axes={}
    for key,loc in joints.items():
        bone=srcbones[mapping[key]]
        q=bone.matrix_local.to_quaternion()
        if key[:-1] in edges:
            nextkey=edges[key[:-1]]+key[-1]
            a=joints[nextkey]-loc
            b=srcbones[mapping[nextkey]].head_local-bone.head_local
            if min(a.length,b.length)>1.e-6:q=a.rotation_difference(b).inverted()@q
        elif key.startswith('hand'):
            # Straighten a palm along the small forearm before copying wrist twist.
            a=loc-joints['fore'+key[-1]]
            b=bone.tail_local-bone.head_local
            if min(a.length,b.length)>1.e-6:q=a.rotation_difference(b).inverted()@q
        axes[key]=q
    if dest!=prev:
        for dep in [*assembly.ancestors(source),source]:
            if dep.type in ('EMPTY','ARMATURE')and dep.name not in dest.objects:
                dest.collection.objects.link(dep)
        C.window.scene=dest
    layer=C.view_layer
    layer.update()
    active=layer.objects.active
    old=[o for o in C.selected_objects]
    arm=bpy.data.armatures.new(root.name+' · 动作骨架')
    control=bpy.data.objects.new(arm.name,arm)
    folder.objects.link(control)
    control.parent=root
    control[BINDER]=source
    control.hide_render=True
    arm.display_type='STICK'
    control.show_in_front=False
    try:
        for o in old:o.select_set(False)
        control.select_set(True)
        layer.objects.active=control
        with C.temp_override(active_object=control,object=control,selected_objects=[control],selected_editable_objects=[control]):
            if not bpy.ops.object.mode_set.poll():raise ValueError('无法进入像素骨架编辑模式')
            bpy.ops.object.mode_set(mode='EDIT')
            try:
                bones={}
                for key,loc in joints.items():
                    b=arm.edit_bones.new(key)
                    b.use_connect=False
                    b.head=loc
                    b.tail=loc+axes[key]@Vector((0,max(.00001,unit*1.7),0))
                    b.align_roll(axes[key]@Vector((0,0,1)))
                    bones[key]=b
                for key,b in bones.items():
                    if key in PARENT:b.parent=bones[PARENT[key]]
            finally:
                bpy.ops.object.mode_set(mode='OBJECT')
        layer.update()
        for key in joints:
            pb=control.pose.bones[key]
            pb.rotation_mode='QUATERNION'
            if key=='hips':
                # Root translation scales with leg length, not oversized hair.
                size=(joints['hips'].z-.5*(joints['shoeL'].z+joints['shoeR'].z))/(floor-shoe)
                locate(pb,source,names[key],joints['hips'],size)
                control['_di_reach']=float(size)
            spin(pb,source,mapping[key])
            if key not in items:continue
            obj=items[key]
            bone=arm.bones[key]
            obj.parent=control;obj.parent_type='BONE';obj.parent_bone=key
            obj.matrix_parent_inverse=(bone.matrix_local@Matrix.Translation((0,bone.length,0))).inverted_safe()
            obj.matrix_basis=Matrix.Translation(joints[key])
        link_expression(items.get('head'),parts)
        root[BOUND]=True
        root['_di_source_rig']=source
        root['_di_control']=control
        control['_di_map']={k:str(v)for k,v in mapping.items()}
        layer.update()
        return control
    finally:
        if control.mode=='EDIT':bpy.ops.object.mode_set(mode='OBJECT')
        control.select_set(False)
        layer.objects.active=active
        for ob in old:
            if ob.name in layer.objects:ob.select_set(True)
        if dest!=prev:
            C.window.scene=prev
            C.window.view_layer=prevlayer
        C.view_layer.update()

