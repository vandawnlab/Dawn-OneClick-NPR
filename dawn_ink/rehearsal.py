# SPDX-License-Identifier: GPL-3.0-or-later
"""A ten-second scrub test for real MMD bones, morphs and a studio sun.
Reversible. It never starts playback, installs a timer or edits an Action."""
import bpy,json,math
from mathutils import Quaternion,Euler
from . import acting,sunlink,convert

SETS={
    'GREET':('招呼',('SOFT','WINK','GASP','LAUGH','SOFT'),1),
    'JOY':('欢笑',('SOFT','LAUGH','RIGHT','GASP','SOFT'),-1),
    'SONG':('轻唱',('SING','SOFT','SING','LAUGH','WINK'),1),
}
BONES={'head':('頭','头','head','mixamorig:head','頭部','头部','bip001 head','j_bip_c_head'),
       'neck':('首','颈','脖子','neck','mixamorig:neck','bip001 neck','j_bip_c_neck'),
       'eyes':('両目','双眼','eyes','両眼','両目先補助')}
def curved(t,knots):
    if t<=knots[0][0]:return knots[0][1]
    for (a,p),(b,q) in zip(knots,knots[1:]):
        if t<=b:
            x=(t-a)/(b-a)
            return p+(q-p)*x*x*(3.-2.*x)
    return knots[-1][1]
def smooth(x):
    x=max(0.,min(1.,x))
    return x*x*(3.-2.*x)
def gate(t,a,b,c,d):
    return smooth((t-a)/(b-a))*smooth((d-t)/(d-c))

def series(style,t,amount=1.):
    t=max(0.,min(10.,float(t)))
    moods=SETS[style][1];direction=SETS[style][2]
    # Smooth through the loop seam. Neck lags the skull; gaze leads the turn.
    knots=((0,0.),(1.72,23.),(3.86,-26.),(5.68,16.),(7.97,-19.),(9.31,9.),(10,0.))
    yaw=lambda f:amount*direction*curved(f,knots)
    tilt=amount*direction*curved(t,((0,0.),(1.48,-4.),(2.68,3.7),(3.9,2.),(5.8,-3.),(7.84,5.),(9.5,-2.),(10,0.)))
    pitch=amount*curved(t,((0,0.),(1.21,4.),(2.34,-2.8),(3.53,3.6),(4.47,-3.),(5.97,-1.8),(7.65,4.),(9.4,-2.4),(10,0.)))
    neck=.205*yaw(max(0.,t-.085))*smooth((10.-t)/.34)
    head=yaw(t)-neck
    look=max(-6.,min(6.,.96*(yaw(t+.14)-yaw(t))-.23*yaw(t)))*smooth(t/.2)*smooth((10.-t)/.28)
    turns={'head':(head,tilt*.83,pitch*.78),'neck':(neck,tilt*.17,pitch*.22),'eyes':(look,0.,-pitch*.26)}
    az=direction*curved(t,((0,-64.),(1.30,66.),(2.69,-45.),(4.32,51.),(5.87,-60.),(7.32,48.),(8.74,-53.),(9.42,17.),(10.,-64.)))
    lifts=curved(t,((0,2.),(1.33,-7.),(3.13,8.),(4.43,-8.),(6.41,3.),(7.72,-4.),(8.79,7.),(10.,2.)))
    weights=[gate(t,*w) for w in ((0.,.37,1.11,1.79),(1.11,1.79,2.87,3.55),(2.87,3.55,5.12,5.87),(5.12,5.87,7.02,7.76),(7.02,7.76,9.36,10.))]
    if style=='SONG':
        for i in (0,2):
            weights[i]*=.32+.68*(.5-.5*math.cos(2*math.pi*t*1.73))
    brow=max(gate(t,.55,.64,.681,.82),gate(t,3.,3.09,3.122,3.268),gate(t,7.25,7.335,7.37,7.49),gate(t,9.41,9.51,9.543,9.69))
    if style=='SONG':brow*=1.-weights[-1]
    blend={}
    for name,weight in zip(moods,weights):
        if weight>.00001:blend[name]=blend.get(name,0.)+weight
    main=max(blend,key=blend.get) if blend else 'REST'
    if brow>.5:main='BLINK'
    return turns,az,lifts,blend,brow,main

def animated(id):
    ad=id.animation_data if id else None
    return bool(ad and (ad.action or ad.nla_tracks or ad.drivers))
def snapshot(ob,s):
    if not convert.eligible(ob) or not ob.select_get():raise ValueError('请在物体模式选中角色网格')
    issue=acting.reason(ob)
    if issue:raise ValueError(issue)
    rig=ob.find_armature()
    if not rig or not rig.is_editable or rig.mode!='OBJECT':raise ValueError('需有可编辑的骨架，并回到物体模式')
    if animated(rig):raise ValueError('骨架已有动画或驱动，试镜不会修改')
    if not 0<=s.aud_size<=1.45:raise ValueError('检查转头角度')
    if ob.dawn_ink_act.get('di_cast_meta'):raise ValueError('请先解除试镜动作绑定')
    if rig.get('_di_rehearsing'):raise ValueError('同一骨架已有试镜，请先退出')
    lookup={b.name.lower():b for b in rig.pose.bones}
    data={}
    for role,choices in BONES.items():
        bone=next((lookup[n.lower()] for n in choices if n.lower() in lookup),None)
        if (not bone or bone.rotation_mode=='AXIS_ANGLE' or any(bone.lock_rotation)
            or (bone.rotation_mode=='QUATERNION' and bone.lock_rotations_4d and bone.lock_rotation_w)
            or any(not c.mute and c.influence>.0001 for c in bone.constraints)):continue
        r=bone.rotation_mode
        data[role]=[bone.name,r,list(bone.rotation_quaternion if r=='QUATERNION' else bone.rotation_euler)]
    if 'head' not in data:raise ValueError('头骨未识别、锁定或受约束，请在可编辑的副本中试镜')
    channels=acting.channels(ob)
    recipes={k:acting.recipe(channels,k)for k in set((*SETS[s.aud_style][1],'BLINK'))}
    if sum(bool(v) for v in recipes.values())<2:raise ValueError('至少需要两种可识别的形态键表情')
    blocks=ob.data.shape_keys.key_blocks
    before={k:float(blocks[k].value) for k in channels if not blocks[k].mute}
    sun=sunlink.resolve(s) if s.aud_light else None
    if sun and (not sun.is_editable or animated(sun) or sun.rotation_mode!='XYZ' or
                sun.data.type!='SUN' or sun.parent or any(sun.lock_rotation) or any(not x.mute and x.influence>.0001 for x in sun.constraints)):sun=None
    if sun and sun.get('_di_rehearsing'):sun=None
    state=ob.dawn_ink_act
    state['di_rig']=rig;rig['_di_rehearsing']=ob
    if sun:state['di_sun']=sun;sun['_di_rehearsing']=ob
    fps=s.id_data.render.fps/s.id_data.render.fps_base
    doc=dict(bones=data,expressions=before,recipes=recipes,style=s.aud_style,size=float(s.aud_size),fps=fps,
             sun=list(sun.rotation_euler) if sun else [],rig=rig.name,light=sun.name if sun else '')
    state['di_take']=json.dumps(doc,ensure_ascii=False)
    return state

def transform(bone,mode,base,angles):
    orient=bone.bone.matrix_local.to_quaternion()
    az,lean,pitch=map(math.radians,angles)
    turn=Quaternion((0,0,1),az)@Quaternion((1,0,0),pitch)@Quaternion((0,1,0),lean)
    initial=Quaternion(base) if mode=='QUATERNION' else Euler(base,mode).to_quaternion()
    result=orient.inverted()@turn@orient@initial
    if mode=='QUATERNION':
        if result.dot(initial)<0:result.negate()
        return result
    return result.to_euler(mode,Euler(base,mode))

def performance(doc,rig,t):
    rotations,az,tilt,blend,brow,main=series(doc['style'],t,doc['size'])
    targets={}
    if 'neck' not in doc['bones']:rotations['head']=tuple(x+y for x,y in zip(rotations['head'],rotations['neck']))
    for role,(name,mode,ori) in doc['bones'].items():
        b=rig.pose.bones[name]
        targets[name]=transform(b,mode,ori,rotations[role])
    pose={k:0. for k in doc['expressions']}
    for kind,power in blend.items():
        for n,value in doc['recipes'][kind].items():
            if n in pose:pose[n]+=value*power
    if brow:
        for n,val in pose.items():
            if acting.expressions.bucket(n) in {'BLINK','SQUINT','WINK','WIDE','JOY'}:pose[n]*=1.-brow
        for n,value in doc['recipes']['BLINK'].items():
            if n in pose:pose[n]+=value*brow
    lamp=(math.radians(57.+tilt),0.,math.radians(az))
    return targets,pose,lamp,(main,rotations['head'][0]+rotations['neck'][0],az)

def valid(state,doc):
    ob=state.id_data;rig=state.get('di_rig');sun=state.get('di_sun')
    if not rig or ob.find_armature()!=rig or rig.get('_di_rehearsing')!=ob or animated(rig) or acting.reason(ob):return False
    if doc['sun'] and (not sun or sun.get('_di_rehearsing')!=ob or animated(sun) or sun.rotation_mode!='XYZ'):return False
    return all(rig.pose.bones.get(b) and rig.pose.bones[b].rotation_mode==mode for b,mode,_ in doc['bones'].values())
def apply(state,t):
    if not state.get('di_take'):return False
    doc=json.loads(state['di_take'])
    if not valid(state,doc):return False
    t=max(0.,min(10.,float(t)))
    rig=state['di_rig'];sun=state.get('di_sun');ob=state.id_data
    targets,values,lamp,info=performance(doc,rig,t)
    for name,rot in targets.items():
        bone=rig.pose.bones[name]
        if bone.rotation_mode=='QUATERNION':bone.rotation_quaternion=rot
        else:bone.rotation_euler=rot
    keys=ob.data.shape_keys.key_blocks
    for key,val in values.items():
        channel=keys.get(key)
        if channel and not channel.mute:channel.value=max(0.,min(1.,val))
    if doc['sun'] and sun:sun.rotation_euler=lamp
    state['di_pos']=t
    state['di_mood']=info[0];state['di_yaw']=info[1]
    return True

def release(state):
    ob=state.id_data;rig=state.get('di_rig');sun=state.get('di_sun')
    doc=json.loads(state['di_take'])
    missed=[]
    if rig and rig.is_editable and not animated(rig) and rig.get('_di_rehearsing')==ob:
        for role,(name,mode,initial) in doc['bones'].items():
            bone=rig.pose.bones.get(name)
            if bone and bone.rotation_mode==mode:
                if mode=='QUATERNION':bone.rotation_quaternion=initial
                else:bone.rotation_euler=initial
            else:missed.append(name)
    else:missed.append('骨架')
    if acting.can_use(ob):
        keys=ob.data.shape_keys.key_blocks
        for name,value in doc['expressions'].items():
            if keys.get(name):keys[name].value=value
            else:missed.append(name)
    else:missed.append('表情')
    if doc['sun']:
        if sun and sun.get('_di_rehearsing')==ob and sun.is_editable and not animated(sun) and sun.rotation_mode=='XYZ':
            sun.rotation_euler=doc['sun']
        else:missed.append('主光')
    for item in (rig,sun):
        if item and item.is_editable and item.get('_di_rehearsing')==ob:del item['_di_rehearsing']
    for k in ('di_rig','di_sun','di_take','di_pos','di_mood','di_yaw'):
        if k in state:del state[k]
    return missed

def get_t(state):return float(state.get('di_pos',0.))
def set_t(state,val):
    if not state.get('di_take'):return
    doc=json.loads(state['di_take'])
    rate=doc.get('fps',30.)
    if rate>=12:val=round(float(val)*rate)/rate
    apply(state,val)
fields={
  'aud_style':bpy.props.EnumProperty(name='试镜段落',items=[(k,v[0],'十秒转头、眨眼和表情变化') for k,v in SETS.items()]),
  'aud_size':bpy.props.FloatProperty(name='转头幅度',min=0.,max=1.45,default=1.,precision=2),
  'aud_light':bpy.props.BoolProperty(name='主光联动',default=True,description='联动未锁定、没有动画和父级的 XYZ 太阳灯')
}
class DAWNINK_OT_take(bpy.types.Operator):
    """在角色原有头骨、形态键和可选主光上拖动十秒试镜，退出还原试调前数值"""
    bl_idname='dawn_ink.rehearse'
    bl_label='十秒试镜'
    bl_options={'REGISTER','UNDO'}
    action:bpy.props.EnumProperty(items=[('START','开始','保存试调前状态'),('END','还原','退出并还原')])
    def execute(self,context):
        ob=context.active_object
        if not ob or ob.type!='MESH' or context.mode!='OBJECT':return {'CANCELLED'}
        state=ob.dawn_ink_act
        if self.action=='END':
            if not state.get('di_take'):return {'CANCELLED'}
            trouble=release(state)
            if trouble:self.report({'WARNING'},'已跳过有变动的通道 · '+' '.join(trouble[:5]))
            return {'FINISHED'}
        if state.get('di_take'):return {'CANCELLED'}
        try:
            snapshot(ob,context.scene.dawn_ink)
            if not apply(state,0.):raise ValueError('无法开始试镜')
        except Exception as exc:
            if state.get('di_take'):release(state)
            self.report({'WARNING'},str(exc));return {'CANCELLED'}
        return {'FINISHED'}

def draw(layout,context,ob,s):
    from .desk import section
    if not ob or ob.type!='MESH' or context.mode!='OBJECT':return False
    st=ob.dawn_ink_act
    active=bool(st.get('di_take'))
    if st.get('di_cast_meta'):
        from . import motion
        motion.draw(section(layout,'试镜动作','ACTION'),st,context.scene)
        return False
    if not active and not (ob.find_armature() and ob.data.shape_keys):return False
    box=section(layout,'十秒试镜','TIME')
    if not active:
        box.row(align=True).prop(s,'aud_style',expand=True)
        row=box.row(align=True)
        row.prop(s,'aud_size',slider=True)
        row.prop(s,'aud_light',toggle=True)
        box.operator('dawn_ink.rehearse',text='开始试镜',icon='PLAY').action='START'
        return False
    title=acting.PRESETS.get(st.get('di_mood','REST'),('自然',))[0]
    box.prop(st,'scrub',slider=True,text='进度（秒）')
    row=box.row(align=True)
    row.label(text='转头 %+.1f°   ·   '%st.get('di_yaw',0.)+title)
    if not st.get('di_sun'):row.label(text='灯光独立')
    bar=box.row(align=True)
    bar.operator('dawn_ink.rehearse',text='退出并还原',icon='LOOP_BACK').action='END'
    bar.operator('dawn_ink.motion',text='保存为动作',icon='ACTION').action='BAKE'
    return True
