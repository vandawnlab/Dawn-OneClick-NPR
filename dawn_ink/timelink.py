# SPDX-License-Identifier: GPL-3.0-or-later
"""Animation dependencies for comparisons. Source actions and NLA stacks stay on their owners."""
import bpy
LINK='_di_motion_source'
FLAG='_di_motion_version'
TRACK='Dawn · 同步原物体'
def timing(src,dest,markers=False):
    """Keep the reference clock, including NTSC and time remapping, not just fps."""
    if not src or src==dest:return
    a,b=src.render,dest.render
    for n in ('fps','fps_base','frame_map_old','frame_map_new'):
        setattr(b,n,getattr(a,n))
    dest.use_preview_range=False
    dest.frame_end=max(src.frame_end,dest.frame_start)
    dest.frame_start=src.frame_start
    dest.frame_end=src.frame_end
    dest.frame_step=src.frame_step
    dest.sync_mode=src.sync_mode
    if src.use_preview_range:
        dest.use_preview_range=True
        dest.frame_preview_end=max(dest.frame_preview_start,src.frame_preview_end)
        dest.frame_preview_start=src.frame_preview_start
        dest.frame_preview_end=src.frame_preview_end
    for n in ('show_subframe','use_audio_scrub'):
        if hasattr(dest,n):setattr(dest,n,getattr(src,n))
    if markers:
        # Binding marker cameras here would override the framing of the review camera.
        for m in src.timeline_markers:
            dest.timeline_markers.new(m.name,frame=m.frame)
    dest[FLAG]=1

def advance(current,dest):
    if not current or not dest or current==dest:return
    src=dest.get('_di_review_source')
    if src and dest.get(FLAG):timing(src,dest)
    dest.frame_set(current.frame_current,subframe=current.frame_subframe)

def read_target(driver,obj,path,name='source'):
    var=driver.variables.new()
    var.type='SINGLE_PROP'
    var.name=name
    a=var.targets[0]
    a.id_type=obj.id_type
    a.id=obj
    a.data_path=path

def mirror(prop,attr,src):
    f=prop.driver_add(attr)
    driver=f.driver
    driver.type='SUM'
    read_target(driver,src,prop.path_from_id(attr))
    return f

def live(old,new):
    """Native dependencies are reevaluated even after save/reload with autoexec off."""
    if new==old or new.data==old.data:raise ValueError('对照需要独立网格')
    new[LINK]=old
    # Share final matrix, including object animation added after the review, not
    # just the action attached when Object.copy() happened. Preserve modifier targets.
    follow=new.constraints.new('COPY_TRANSFORMS')
    follow.name=TRACK
    follow.target=old
    follow.owner_space='WORLD'
    follow.target_space='WORLD'
    follow.mix_mode='REPLACE'
    src=old.data.shape_keys
    dst=new.data.shape_keys
    if src is None or dst is None:return 0
    if src==dst:raise ValueError('无法隔离形态键副本')
    if not src.use_relative:
        dst.animation_data_clear()
        mirror(dst,'eval_time',src)
        return 1
    targets=[b for b in dst.key_blocks if b!=dst.reference_key and src.key_blocks.get(b.name)]
    if not targets:return 0
    # One output driver per channel. The source may itself use actions, NLA or
    # scripted controllers. The new driver only reads its evaluated float.
    dst.animation_data_clear()
    for b in targets:
        mirror(b,'value',src)
        if b.is_property_readonly('mute'):continue
        try:mirror(b,'mute',src)
        except (TypeError,RuntimeError):pass
    return len(targets)

def camera_box(parts,lo,hi):
    """Include the undistorted rest height even when the first pose is crouched."""
    from mathutils import Vector
    from .assembly import armature
    import numpy as np
    arms={armature(x)for x in parts}
    arms.discard(None)
    if len(arms)!=1:return lo,hi
    rig=next(iter(arms))
    a=rig.animation_data
    if not a or not (a.action or a.nla_tracks):return lo,hi
    rest=[]
    for part in parts:
        v=part.data.vertices
        if not len(v):continue
        p=np.empty((len(v),3),np.float32)
        v.foreach_get('co',p.reshape(-1))
        row=np.asarray(part.matrix_world)[2]
        z=p@row[:3]+row[3]
        rest.extend((float(np.min(z)),float(np.max(z))))
    if rest and np.isfinite(rest).all()and max(rest)-min(rest) < (hi.z-lo.z)*3:
        lo,hi=lo.copy(),hi.copy()
        lo.z=min(lo.z,min(rest));hi.z=max(hi.z,max(rest))
        pad=(hi.z-lo.z)*.015
        hi.z+=pad;lo.z-=pad
    return lo,hi

