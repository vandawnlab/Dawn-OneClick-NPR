# SPDX-License-Identifier: GPL-3.0-or-later
"""Commit the interactive preview as a native multislotted Action.
No handlers or executable drivers. Unlinking keeps the action for future use."""
import bpy,json,math
from . import rehearsal,acting

def reduce_keys(series,tolerance):
    # Split at the largest interpolation error. Test at all source frames.
    # Avoid overshoots around the shortest blinks and lip shapes.
    keep={0,len(series)-1}
    todo=[(0,len(series)-1)]
    while todo:
        a,b=todo.pop()
        if b<=a+1:continue
        ya=series[a];m=(series[b]-ya)/(b-a)
        err,j=max((abs(series[i]-ya-m*(i-a)),i)for i in range(a+1,b))
        if err>tolerance:
            keep.add(j)
            todo.extend(((a,j),(j,b)))
    return sorted(keep)

def fill(bag,path,channel,label,values,start,tol):
    idx=reduce_keys(values,tol)
    f=bag.fcurves.new(path,index=channel,group_name=label)
    f.keyframe_points.add(len(idx))
    for p,j in zip(f.keyframe_points,idx):
        p.co=(start+j,values[j])
        p.interpolation='LINEAR'
    f.update()
    return len(idx)

def bind(action,track,owner,title):
    slot=action.slots.new(id_type=owner.id_type,name=title)
    return slot,track.channelbag(slot,ensure=True)

def author(scene,state):
    doc=json.loads(state['di_take'])
    if not rehearsal.valid(state,doc):raise ValueError('试镜后绑定已变化，请退出并检查')
    ob=state.id_data
    rig=state['di_rig']
    sun=state.get('di_sun') if doc['sun'] else None
    keys=ob.data.shape_keys
    for key in doc['expressions']:
        if not keys.key_blocks.get(key) or keys.key_blocks[key].mute:raise ValueError('表情通道已变动，请先退出试镜')
    rate=scene.render.fps/scene.render.fps_base
    if not 1.<=rate<=240.:raise ValueError('支持每秒 1 至 240 帧')
    start=scene.frame_start
    duration=round(10.*rate)
    if start+duration>1048574:raise ValueError('请调低场景起始帧')
    frames=[rehearsal.performance(doc,rig,k*10./duration) for k in range(duration+1)]
    a=bpy.data.actions.new('Dawn Ink · '+rehearsal.SETS[doc['style']][0]+' / '+ob.name[:32])
    assignments=[]
    count=0
    meta={}
    position=state.scrub
    try:
        layer=a.layers.new('十秒试镜')
        strip=layer.strips.new(type='KEYFRAME')
        slot,bag=bind(a,strip,rig,'01 · 转头与视线')
        assignments.append(('rig',rig,slot))
        for role,(name,mode,_) in doc['bones'].items():
            b=rig.pose.bones[name]
            prop='rotation_quaternion' if mode=='QUATERNION' else 'rotation_euler'
            for j in range(4 if mode=='QUATERNION' else 3):
                vals=[v[0][name][j] for v in frames]
                count+=fill(bag,b.path_from_id(prop),j,name,vals,start,.000097)
        morph,bag=bind(a,strip,keys,'02 · 表情')
        assignments.append(('keys',keys,morph))
        for key,base in doc['expressions'].items():
            block=keys.key_blocks[key]
            vals=[min(block.slider_max,max(block.slider_min,max(0.,min(1.,v[1][key]))))for v in frames]
            if max(vals)<1.e-7 and abs(base)<1.e-7:continue
            count+=fill(bag,block.path_from_id('value'),0,'表情',vals,start,.00095)
        if sun:
            light,bag=bind(a,strip,sun,'03 · 主光')
            assignments.append(('sun',sun,light))
            for j in range(3):
                count+=fill(bag,'rotation_euler',j,'主光',[v[2][j]for v in frames],start,.00017)
        if not rehearsal.valid(state,doc):raise ValueError('试镜目标已变化')
        a['_di_motion']='0.7'
        a.use_fake_user=True
        meta=dict(start=start,end=start+duration-1,doc=doc,
                  slots={name:slot.handle for name,obj,slot in assignments},
                  created=[name for name,obj,_ in assignments if not obj.animation_data])
        # Only change animation owners once ALL slots have been populated.
        rehearsal.release(state)
        for name,obj,slot in assignments:
            ad=obj.animation_data_create()
            ad.action=a
            ad.action_slot=slot
            if ad.action_slot!=slot:raise ValueError('动作槽绑定失败')
            state['di_owner_'+name]=obj
        state['di_commit']=a
        state['di_cast_meta']=json.dumps(meta,ensure_ascii=False)
        scene.frame_set(scene.frame_current,subframe=scene.frame_subframe)
        return a,count,meta
    except Exception:
        for name,obj,slot in assignments:
            ad=obj.animation_data
            if ad and ad.action==a:
                ad.action=None
                if name in meta.get('created',[]) and not rehearsal.animated(obj):obj.animation_data_clear()
            if 'di_owner_'+name in state:del state['di_owner_'+name]
        for key in ('di_commit','di_cast_meta'):
            if key in state:del state[key]
        a.use_fake_user=False
        if not a.users:bpy.data.actions.remove(a)
        if not state.get('di_take'):
            state['di_rig']=rig;rig['_di_rehearsing']=ob
            if sun:state['di_sun']=sun;sun['_di_rehearsing']=ob
            state['di_take']=json.dumps(doc,ensure_ascii=False)
            rehearsal.apply(state,position)
        raise

def unlink(state):
    ob=state.id_data
    a=state.get('di_commit')
    meta=json.loads(state['di_cast_meta'])
    doc=meta['doc'];missed=[]
    for role,handle in meta['slots'].items():
        name='di_owner_'+role
        obj=state.get(name)
        ad=obj.animation_data if obj else None
        bound=ad and a and ad.action==a and ad.action_slot and ad.action_slot.handle==handle
        if not obj or not obj.is_editable or (ad and ((ad.action and not bound) or ad.drivers or ad.nla_tracks)):
            missed.append(role)
            continue
        if bound:ad.action=None
        if role in meta['created'] and not rehearsal.animated(obj):obj.animation_data_clear()
        if role=='rig' and obj==ob.find_armature():
            for b,mode,old in doc['bones'].values():
                bone=obj.pose.bones.get(b)
                if not bone or bone.rotation_mode!=mode:
                    missed.append(b);continue
                if mode=='QUATERNION':bone.rotation_quaternion=old
                else:bone.rotation_euler=old
        elif role=='keys' and obj==ob.data.shape_keys and acting.can_use(ob):
            for key,old in doc['expressions'].items():
                if obj.key_blocks.get(key):obj.key_blocks[key].value=old
                else:missed.append(key)
        elif role=='sun' and obj.rotation_mode=='XYZ':obj.rotation_euler=doc['sun']
        else:missed.append(role)
    for key in ['di_commit','di_cast_meta','di_owner_rig','di_owner_keys','di_owner_sun']:
        if key in state:del state[key]
    return missed

class DAWNINK_OT_motion(bpy.types.Operator):
    """将当前十秒试镜写入全新的可编辑动作。从场景起始帧开始，保留原有帧范围"""
    bl_idname='dawn_ink.motion'
    bl_label='保存试镜动作'
    bl_options={'REGISTER','UNDO'}
    action:bpy.props.EnumProperty(items=[('BAKE','保存为动作','骨架、形态键与可选的主光共用一个新动作'),('UNLINK','解除绑定并还原','保留动作数据块，恢复原姿态')])
    def execute(self,context):
        ob=context.active_object
        if not ob or ob.type!='MESH' or not ob.is_editable or context.mode!='OBJECT':return {'CANCELLED'}
        st=ob.dawn_ink_act
        try:
            if self.action=='BAKE':
                if not st.get('di_take') or st.get('di_cast_meta'):return {'CANCELLED'}
                a,n,m=author(context.scene,st)
                self.report({'INFO'},'动作已绑定 · %d–%d 帧 · %d 个关键帧'%(m['start'],m['end'],n))
            else:
                if not st.get('di_cast_meta'):return {'CANCELLED'}
                missed=unlink(st)
                if missed:self.report({'WARNING'},'跳过已变动的目标 · '+' '.join(missed[:4]))
                else:self.report({'INFO'},'已还原。动作保留在动作编辑器中')
            return {'FINISHED'}
        except Exception as e:
            self.report({'WARNING'},str(e)[:128])
            return {'CANCELLED'}
def draw(box,st,scene):
    info=json.loads(st['di_cast_meta'])
    a=st.get('di_commit')
    box.label(text=a.name if a else '动作已移除',icon='ACTION')
    box.label(text='第 %d 至 %d 帧  ·  可在动作编辑器调整'%(info['start'],info['end']))
    if scene.frame_end<info['end']:box.label(text='范围较短，请按需调高场景结束帧',icon='INFO')
    box.operator('dawn_ink.motion',text='保留动作并还原',icon='LOOP_BACK').action='UNLINK'
