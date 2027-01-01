# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-slot jewellery, trim and metal. The source textures are read-only."""
import bpy,math
from . import portrait,tune,convert
from .shaders import new,put

ELIGIBLE={'CLOTH','SILK','LEATHER','LACE','PAPER','METAL','ACCESSORY','WEAPON','GEM'}
CHOICES=[('AUTO','按材质识别','金属槽按色相与亮度分区，衣料只选择暖金边'),
    ('TRIM','仅暖金纹饰','按原画暖金比例筛出滚边与胸前配件'),
    ('ALLOY','混合金属','按底色区分暖金、银白和深色金属'),
    ('GOLD','暖金','当前槽使用金色反射'),('SILVER','冷银','当前槽使用冷色反射'),
    ('STEEL','深铁','窄反光与蓝灰暗带'),('PEARL','珠光','宽柔和正面亮斑与透色边缘'),
    ('MAP','RGB 分区图','R 暖金，G 冷银，B 深铁，黑色保留底色。使用活动 UV'),
    ('OFF','不加分区反光','保留当前画风的基础明暗')]
NAMES={k:name for k,name,_ in CHOICES}
INDEX={'OFF':0.,'TRIM':1.,'ALLOY':2.,'GOLD':3.,'SILVER':3.,'STEEL':3.,'MAP':3.,'PEARL':4.}
COL={'GOLD':(1.,0.,0.,1.),'SILVER':(0.,1.,0.,1.),'STEEL':(0.,0.,1.,1.)}
NAME='DI · Alloy controls'
KEYS=['foil_power','foil_band','foil_spread','foil_threshold']
MODE='分区模式'
MAP='分区色'
POWER='材质反光'
overrides={}

def default(role):
    if role in {'METAL','WEAPON'}:return 'ALLOY'
    if role=='GEM':return 'PEARL'
    return 'TRIM'
def master(s):
    g=bpy.data.node_groups.new('Dawn Ink · 金属分区','ShaderNodeTree')
    try:
        tune.create(g,s,'METAL',None)
        src=g.nodes[tune.ID]
        out=new(g,'NodeGroupOutput',0,0,'金属 · 角色控制')
        src.location=(-315,0)
        for i,key in enumerate(KEYS):
            sc=g.interface.new_socket(name=tune.DEFS[key][0],in_out='OUTPUT',socket_type='NodeSocketFloat')
            g.links.new(src.outputs[i],out.inputs[i])
    except Exception:
        bpy.data.node_groups.remove(g)
        raise
    return g
def connect(g,rig):
    for key,typ in [(MODE,'Float'),(MAP,'Color'),(POWER,'Float')]:
        sc=g.interface.new_socket(name=key,in_out='INPUT',socket_type='NodeSocket'+typ)
        if key==POWER:
            sc.min_value=0;sc.max_value=2;sc.default_value=1.
        if key==MODE:sc.min_value=0;sc.max_value=4
    ctrl=new(g,'ShaderNodeGroup',-2100,-5750,'金属 · 统一调节')
    ctrl.node_tree=rig
    ctrl.name=NAME
    return ctrl
def units(mat):
    if not mat or not mat.node_tree:return []
    return [n for n in mat.node_tree.nodes if n.type=='GROUP' and n.node_tree and
            n.inputs.get(MODE) and n.inputs.get(MAP) and n.inputs.get(POWER)
            and n.node_tree.nodes.get(NAME)]
def settings(mat):
    sources=units(mat) if convert.managed(mat) else []
    if not sources:return 'AUTO',None,1.
    return mat.get('_di_zone','AUTO'),mat.get('_di_zone_image'),sources[0].inputs[POWER].default_value
def install(mat,zone,image=None,strength=1.):
    targets=units(mat)
    if not targets:return False
    if zone not in NAMES:raise ValueError('金属分区无效')
    if zone=='MAP' and (not image or not all(image.size)):raise ValueError('请选择有效的分区图')
    t=mat.node_tree
    saved=zone
    if zone=='AUTO':zone=default(mat.get(convert.ROLE))
    tex=next((n for n in t.nodes if n.type=='TEX_IMAGE' and n.get('_di_alloy_map')),None)
    if zone=='MAP':
        if not tex:
            ref=targets[0]
            tex=new(t,'ShaderNodeTexImage',ref.location.x-346,ref.location.y-410,'金属分区 · R 金  G 银  B 铁')
            tex['_di_alloy_map']=True
        tex.image=image
        mat['_di_zone_image']=image
    else:
        if tex:t.nodes.remove(tex)
        if '_di_zone_image' in mat:del mat['_di_zone_image']
    for n in targets:
        n.inputs[MODE].default_value=INDEX[zone]
        n.inputs[POWER].default_value=min(2.,max(0.,strength))
        if zone=='MAP':
            t.links.new(tex.outputs['Color'],n.inputs[MAP])
        else:n.inputs[MAP].default_value=COL.get(zone,(0.,0.,0.,1.))
    mat['_di_zone']=saved
    return True

def apply(g,col,base,N,V,L,ndh,face,lights,ctrl):
    p=portrait.Graph(g,-1830,-5650)
    v,m=p.vec,p.math
    def plus(a,b):return m('ADD',a,b)
    def sub(a,b):return m('SUBTRACT',a,b)
    def mul(a,b):return m('MULTIPLY',a,b)
    def ramp(f,a,b,label=''):return p.ramp(f,a,b,label)
    def sat(a):return m('MINIMUM',1.,m('MAXIMUM',0.,a))
    def select(k):return m('LESS_THAN',m('ABSOLUTE',sub(mode,k)),.25)
    power,cut,width,thresh=ctrl.outputs[:4]
    inputs=p.node('NodeGroupInput').outputs
    mode,mask=inputs[MODE],inputs[MAP]
    # Pure material colours are classified in linear space. Relative
    # channel differences exclude bright white cotton and red ribbons.
    r,green,b=p.split(base)
    top=m('MAXIMUM',.012,m('MAXIMUM',b,m('MAXIMUM',r,green)))
    hue=m('DIVIDE',sub(r,b),top)
    gb=m('DIVIDE',sub(green,b),top)
    amber=mul(ramp(hue,thresh,plus(thresh,.12),'暖金筛选'),ramp(gb,.055,.188))
    amber=mul(amber,ramp(m('DIVIDE',green,m('MAXIMUM',r,.02)),.22,.42))
    warm=mul(amber,ramp(r,.15,.36,'保留深色布料'))
    mixed=select(2.)
    trim=select(1.)
    manual=select(3.)
    perl=select(4.)
    steel=mul(sub(1.,amber),ramp(top,.36,.083,'深色与银面分界'))
    cool=sub(1.,plus(amber,steel))
    auto=p.combine(plus(mul(trim,warm),mul(mixed,amber)),mul(mixed,cool),mul(mixed,steel))
    zones=v('ADD',auto,v('SCALE',mask,manual),'分区图覆盖')
    total=v('DOT_PRODUCT',zones,(1.,1.,1.))
    active=sat(plus(total,perl))
    weights=v('SCALE',zones,m('DIVIDE',1.,m('MAXIMUM',.001,total)))
    warm,cool,deep=p.split(weights)
    gold=v('SCALE',(1.,.726,.327),warm)
    silver=v('SCALE',(.718,.856,1.),cool)
    iron=v('SCALE',(.506,.649,.897),deep)
    tint=v('ADD',v('ADD',gold,silver),v('ADD',iron,v('SCALE',(.968,.873,1.),perl)))
    # A narrow bright stripe is flanked by a coloured shelf and a cool cut.
    half=m('MAXIMUM',.0,ndh)
    flip=v('DOT_PRODUCT',v('REFLECT',v('SCALE',V,-1.),N),L)
    nt=mul(width,sub(1.,mul(.39,deep)))
    glint=ramp(half,sub(1.,mul(nt,.084)),sub(1.,mul(nt,.014)),'窄亮带')
    soft=ramp(half,sub(1.,mul(nt,.342)),sub(1.,mul(nt,.09)),'反光中间色')
    low=m('ABSOLUTE',sub(flip,cut))
    hot=mul(ramp(low,mul(.171,nt),mul(.051,nt),'游走的金属亮边'),sub(1.,mul(.65,perl)))
    dark=ramp(m('ABSOLUTE',sub(flip,sub(cut,.29))),.235,.096,'明暗分隔')
    edge=mul(ramp(face,.54,.12,'金属侧缘'),ramp(v('DOT_PRODUCT',N,L),-.52,.22))
    strength=mul(power,inputs[POWER])
    cutoff=1.
    if lights:cutoff=m('MINIMUM',1.,lights['sun_target'][2])
    # Soft rolloff in light materials. The dark notch belongs to this light only.
    cut_amt=mul(mul(mul(dark,active),cutoff),mul(strength,sub(.257,mul(perl,.18))))
    body=v('MULTIPLY',col,v('SUBTRACT',(1.,1.,1.),v('SCALE',(.84,.98,.71),m('MINIMUM',cut_amt,.66))))
    other=mul(soft,plus(.119,mul(perl,.15)))
    refl=plus(plus(mul(glint,.48),other),plus(mul(hot,.306),mul(edge,.193)))
    spec=v('SCALE',tint,mul(refl,cutoff))
    if lights:
        spec=v('MULTIPLY',spec,lights['sun_target'][1])
        for k in ('light_rim','light_local','light_fill'):
            if k not in lights:continue
            ray,colour,gain=lights[k]
            lobe=ramp(v('DOT_PRODUCT',v('NORMALIZE',v('ADD',V,ray)),N),.853,.988,'金属次反射')
            val=mul(mul(gain,lobe),.122 if k!='light_fill' else .065)
            spec=v('ADD',spec,v('SCALE',v('MULTIPLY',colour,tint),val))
    detail=v('SCALE',spec,mul(active,strength))
    ceiling=v('MAXIMUM',(.14,.14,.14),v('SUBTRACT',(1.02,1.02,1.02),v('SCALE',body,.76)))
    return v('ADD',body,v('MULTIPLY',detail,ceiling),'分区金属 · 保留底色')

class DAWNINK_OT_zone(bpy.types.Operator):
    """给活动材质槽指定反光分区。只改 Dawn Ink 副本，同槽中可按 RGB 蒙版分色"""
    bl_idname='dawn_ink.zone'
    bl_label='应用到当前槽'
    bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        s=context.scene.dawn_ink
        ob=context.active_object
        if context.mode!='OBJECT' or not convert.eligible(ob) or not ob.select_get():
            self.report({'WARNING'},'请选择当前角色网格')
            return {'CANCELLED'}
        mat=ob.active_material
        if not convert.managed(mat) or not units(mat):
            self.report({'WARNING'},'先选衣料、纸张、金属、饰品、武器或宝石槽，开启分区并更新')
            return {'CANCELLED'}
        if mat.users>1:
            other=any(sl.material==mat for obj in bpy.data.objects if obj.type=='MESH'
                    for i,sl in enumerate(obj.material_slots) if obj!=ob or i!=ob.active_material_index)
            if other:
                self.report({'WARNING'},'当前槽与别处共用，单选并更新后再指定分区')
                return {'CANCELLED'}
        try:
            install(mat,s.zone_choice,s.zone_map,strength=settings(mat)[2])
        except (ValueError,TypeError) as ex:
            self.report({'WARNING'},str(ex))
            return {'CANCELLED'}
        return {'FINISHED'}

def record(ob):
    from . import bank
    rows={}
    images={}
    for i,slot in enumerate(ob.material_slots):
        mat=slot.material
        if not convert.managed(mat) or not units(mat):continue
        choice,img,power=settings(mat)
        if choice=='AUTO' and not img and abs(power-1.)<.0005:continue
        ref=''
        if img:
            ref=str(img.name)
            if ref not in images:images[ref]=bank.pack_image(img)
        rows[str(i)]=[choice,ref,power]
    return dict(slots=rows,images=images)
def read(ob,record):
    from . import bank
    obj=record.get('alloy',{})
    if not isinstance(obj,dict) or not isinstance(obj.get('slots',{}),dict) or not isinstance(obj.get('images',{}),dict):
        raise ValueError('分区数据无效')
    result={}
    for k,row in obj.get('slots',{}).items():
        if not isinstance(k,str) or not k.isdecimal() or int(k)>=len(ob.material_slots) or not isinstance(row,list) or len(row)!=3:
            raise ValueError('分区索引无效')
        mode,ref,power=row
        if not isinstance(mode,str) or mode not in NAMES or not isinstance(ref,str) or not isinstance(power,(float,int)) or not math.isfinite(power) or not 0<=power<=2:raise ValueError('分区参数无效')
        img=None
        if mode=='MAP':
            img=bank.read_image(obj.get('images',{}).get(ref))
            if not img:raise ValueError('找不到档案中的分区图')
        result[int(k)]=(mode,img,power)
    return result
def slot_name(ob,i):
    mat=ob.material_slots[i].material
    if not mat:return '空材质'
    src=mat.get(convert.SOURCE)
    return '%02d   %s'%(i+1,src.name if src else mat.name)

class DAWNINK_OT_pick_zone(bpy.types.Operator):
    """定位材质槽并显示该槽当前的分区设置"""
    bl_idname='dawn_ink.pick_zone'
    bl_label='选分区材质'
    bl_options={'INTERNAL'}
    slot:bpy.props.IntProperty(min=0)
    def execute(self,context):
        ob=context.active_object
        if not convert.eligible(ob) or self.slot>=len(ob.material_slots):return {'CANCELLED'}
        mat=ob.material_slots[self.slot].material
        if not units(mat):return {'CANCELLED'}
        ob.active_material_index=self.slot
        mode,img,_=settings(mat)
        s=context.scene.dawn_ink
        s.zone_choice=mode;s.zone_map=img
        return {'FINISHED'}

class DAWNINK_MT_zones(bpy.types.Menu):
    bl_idname='DAWNINK_MT_zones'
    bl_label='分区材质'
    def draw(self,context):
        ob=context.active_object
        if not convert.eligible(ob):return
        rows=[i for i,slot in enumerate(ob.material_slots) if units(slot.material)]
        if not rows:self.layout.label(text='请先在金属页启用分区，更新材质')
        # Plain names only. Material thumbnail previews duplicate evaluated
        # light and shape-key graphs and are slow on complex MMD outfits.
        row=self.layout.row()
        for j,i in enumerate(rows):
            if not j%16:col=row.column()
            mat=ob.material_slots[i].material
            mode=mat.get('_di_zone','AUTO')
            if mode=='AUTO':mode=default(mat.get(convert.ROLE))
            label=slot_name(ob,i)+'    ·    '+NAMES.get(mode,'')
            col.operator('dawn_ink.pick_zone',text=label,
                icon='CHECKMARK' if i==ob.active_material_index else 'MATERIAL').slot=i

classes=(DAWNINK_OT_zone,DAWNINK_OT_pick_zone,DAWNINK_MT_zones)
