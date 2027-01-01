# SPDX-License-Identifier: GPL-3.0-or-later
"""Portable character presets. Exact matching is independent of the object name."""
import base64
import hashlib
import json
import math
import re
from pathlib import Path
import bpy
import numpy as np
from . import profiles,operators,convert,normals,sdf2,tune
FORMAT='dawn.ink.character/2'
LIMIT=48*1024*1024
# A deliberate allow-list. No paths, arbitrary RNA, driver expressions, operators,
# output settings, object names as executable data, or environment preferences.
KEYS="""foil_zones foil_power foil_band foil_spread foil_threshold
trace_mode trace_bias trace_mix trace_span trace_gain
pen_enable pen_style pen_mix pen_shift pen_slant pen_flecks hair_ink
face_act act_strength act_eye act_lip nose_power nose_scale nose_y nose_tint bangs_rig bangs_auto bangs_precision
bangs_span bangs_reach auto_eyes iris_rim iris_gradient eye_glint glint_x glint_y glint_size glint_tint
hair_v2 hair_travel hair_follow hair_echo hair_tip hair_tip_tint hair_relief hair_paint hair_reverse
bounce bounce_color warm_key cool_fill fill_power rim_tint rim_span rim_wrap medium
physical face_physical saturation mmd_rough mmd_metal mmd_scatter mmd_sss_scale center_guard
dot_scale hatching paper_strength pixel_mode pixel_size pixel_lines pixel_palette pixel_levels pixel_grid pixel_height sprite_colors sprite_face sprite_ink sprite_ink_color sprite_stable
eye_depth metal_steps face_tint hair_tint hair_break stable_alpha strand_cut line_support screen_adapt ink_near ink_far ink_fade
brow_enable brow_visibility eye_visibility screen_width screen_threshold screen_opacity
sdf_mode sdf_dual sdf_steps sdf_shape sdf_rg sdf_reverse sdf_mirror sdf_offset sdf_soft sdf_y sdf_front
bangs bangs_group bangs_range bangs_lift bangs_feather bangs_strength bangs_height bangs_tint
hair_aniso hair_axis stability bands palette threshold softness shadow ink ink_color shell shell_width
rim spec mmd_face face_depth face_edge face_softness smoothing smooth_single glass_mix hair_form
hair_sheen hair_line hair_width map_relief mmd_layers""".split()
IMAGES=('hair_image','sdf_image','trace_guide')

def values(s):
    def capture(v):
        if isinstance(v,(float,int,str,bool)):return v
        return list(v)
    return {k:capture(getattr(s,k)) for k in KEYS}

def remember(group,s):
    group['_di_snapshot']=json.dumps(values(s),ensure_ascii=False,separators=(',',':'))
    for name in IMAGES:
        img=getattr(s,name)
        if name=='trace_guide' and s.trace_mode not in {'MASK','CUT'}:continue
        if img and (name!='sdf_image' or s.sdf_mode in {'MAP','PROJECT'}):
            group['_di_ref_'+name]=img
    if s.bangs_object:group['_di_bangs_ref']=s.bangs_object

def normalized(name):
    return re.sub(r'\.\d{3,}$','',name.strip()).casefold()

def origin(m):
    return m.get(convert.SOURCE) if convert.managed(m) else m

def fingerprint(ob):
    """Keep renamed copies compatible, reject a costume with a different mesh."""
    h=hashlib.sha256()
    base=ob.data
    verts=np.empty(len(base.vertices)*3,dtype=np.float32)
    base.vertices.foreach_get('co',verts)
    # Relative coordinates are stable under uniform PMX import scaling.
    if len(verts):
        co=verts.reshape(-1,3)
        lo=co.min(axis=0)
        box=max(float(np.ptp(co,axis=0).max()),1.e-6)
        h.update(np.rint((co-lo)*(4096./box)).astype('<i4').tobytes())
    for seq,prop in ((base.polygons,'material_index'),(base.loops,'vertex_index')):
        indices=np.empty(len(seq),dtype=np.int32)
        seq.foreach_get(prop,indices)
        h.update(indices.astype('<i4').tobytes())
    slots=[]
    for sl in ob.material_slots:
        m=origin(sl.material)
        images=[]
        if m and m.node_tree:
            for node in m.node_tree.nodes:
                if node.type=='TEX_IMAGE' and node.image:
                    img=node.image
                    images.append(normalized(Path(img.filepath or img.name).name))
        slots.append((normalized(m.name) if m else '',sorted(images)))
    h.update(json.dumps(slots,ensure_ascii=False).encode('utf8'))
    return h.hexdigest()

def folder(s,create=False):
    if s.profile_folder.strip():
        path=Path(bpy.path.abspath(s.profile_folder)).resolve()
    else:
        config=bpy.utils.user_resource('CONFIG',create=create)
        if not config:raise ValueError('请指定角色库目录')
        path=Path(config)/'DawnInk'/'Characters'
    if create:path.mkdir(parents=True,exist_ok=True)
    return path

def tag(raw):
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):return 'png'
    if raw.startswith(b'\xff\xd8\xff'):return 'jpg'
    if raw.startswith(b'BM'):return 'bmp'
    if raw[:4]==b'RIFF' and raw[8:12]==b'WEBP':return 'webp'
    if raw.startswith(b'v/1\x01'):return 'exr'
    raise ValueError('遮罩请用 PNG、JPEG、BMP、WebP 或 EXR')

def pack_image(img):
    if img.is_dirty:raise ValueError('请先保存有改动的遮罩 · '+img.name)
    if img.packed_file:raw=bytes(img.packed_file.data)
    else:
        src=Path(bpy.path.abspath(img.filepath,library=img.library))
        if src.stat().st_size>16*1024*1024:raise ValueError('单张遮罩最大 16 MB')
        raw=src.read_bytes()
    if len(raw)>16*1024*1024:raise ValueError('单张遮罩最大 16 MB')
    record={'format':tag(raw),'pixels':base64.b64encode(raw).decode('ascii'),'space':img.colorspace_settings.name}
    if img.get('_di_guide_for'):record['guide_for']=img['_di_guide_for']
    return record

def read_image(data):
    if not data:return None
    import tempfile
    raw=base64.b64decode(data['pixels'],validate=True)
    typ=tag(raw)
    if len(raw)>16*1024*1024:raise ValueError('单张遮罩最大 16 MB')
    space=data.get('space','Non-Color')
    source=data.get('guide_for','')
    if source and (not isinstance(source,str) or not re.fullmatch('[a-f0-9]{24}',source)):raise ValueError('微调图标记有误')
    key=hashlib.sha256(raw+str(space).encode()+source.encode()).hexdigest()
    old=next((img for img in bpy.data.images if img.get('_di_map_key')==key and img.packed_file and not img.is_dirty),None)
    if old:return old
    with tempfile.TemporaryDirectory(prefix='di05_') as td:
        fn=Path(td)/('DI-map-'+key[:10]+'.'+typ)
        fn.write_bytes(raw)
        img=bpy.data.images.load(str(fn),check_existing=False)
        try:
            if not img.size[0] or not img.size[1]:raise ValueError('无法读取遮罩')
            img.colorspace_settings.name=space
            img.pack()
            img['_di_map_key']=key
            if source:img['_di_guide_for']=source
        except Exception:
            bpy.data.images.remove(img)
            raise
    return img

def make_record(ob,s):
    if not convert.eligible(ob):raise ValueError('请选择一个角色网格')
    mod=normals.modifier(ob)
    group=mod.node_group if mod else {}
    info=json.loads(group.get('_di_snapshot','{}')) or values(s)
    for _,_,node,keys in reversed(tune.nodes(ob)):
        for key,socket in zip(keys,node.inputs):
            if key in KEYS and not socket.is_linked:info[key]=float(socket.default_value)
    if info.get('medium')=='PIXEL' and s.medium=='PIXEL' and s.pixel_mode:
        for name,value in values(s).items():
            if name.startswith(('sprite_','pixel_')):info[name]=value
    from . import cast
    ink=next(cast.tint_nodes(ob),None)
    tint=list(ink.default_value) if ink else []
    actor=s.profile_name.strip() or ob.name.removesuffix('_mesh')
    costume=s.profile_costume.strip()
    roles=[]
    for slot in ob.material_slots:
        m=slot.material
        if convert.managed(m):role=m.get(convert.ROLE)
        else:role=profiles.classify(ob,m,convert.inspect(m)[0]) if m else 'GENERAL'
        roles.append([role,bool(convert.managed(m) and m.get('_di_sample'))])
    if not roles:raise ValueError('当前网格没有材质槽')
    extra=group.get('_di_bangs_ref') if group.get('_di_snapshot') else s.bangs_object
    masks={}
    for name in IMAGES:
        img=group.get('_di_ref_'+name) if group.get('_di_snapshot') else getattr(s,name)
        if img and (name!='sdf_image' or info['sdf_mode'] in {'MAP','PROJECT'}):
            masks[name]=pack_image(img)
    from . import alloy
    return {'alloy':alloy.record(ob),'format':FORMAT,'actor':actor[:72],'costume':costume[:72],
        'fingerprint':fingerprint(ob),'slots':roles,'settings':info,
        'brush':sdf2.strokes(group.get('_di_sdf_image')),'maps':masks,
        'face_tint_live':tint,'fringe':extra.name if extra else ''}

def save(ob,s):
    data=make_record(ob,s)
    root=folder(s,True)
    name=' · '.join(filter(None,(data['actor'],data['costume'])))
    safe=re.sub(r'[\/\\:*?"<>|\x00-\x1f]','_',name).strip('. ')[:58] or '角色'
    stem='DI-'+safe+'-'+data['fingerprint'][:8]
    body=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False).encode('utf8')
    if len(body)>LIMIT:raise ValueError('角色档案过大')
    for i in range(10000):
        path=root/(stem+('-%03d'%i if i else '')+'.di.json')
        try:
            with path.open('xb') as dst:dst.write(body)
            return path
        except FileExistsError:continue
    raise ValueError('同名档案过多，请另选角色名称')

def read(path):
    if path.stat().st_size>LIMIT:raise ValueError('档案过大')
    data=json.loads(path.read_text(encoding='utf8'))
    if not isinstance(data,dict) or data.get('format')!=FORMAT:raise ValueError('角色档案版本不支持')
    if not re.fullmatch('[0-9a-f]{64}',data['fingerprint']):raise ValueError('档案签名无效')
    if not all(isinstance(data[k],str) for k in ('actor','costume','fringe')):raise ValueError('名称无效')
    if any(not isinstance(r,list) or len(r)!=2 or r[0] not in profiles.LOOKS or type(r[1])!=bool for r in data['slots']):
        raise ValueError('材质对应无效')
    if not isinstance(data['settings'],dict) or not isinstance(data['maps'],dict):raise ValueError('参数格式错误')
    tone=data.get('face_tint_live',[])
    if tone and (len(tone)!=4 or not all(isinstance(x,(int,float)) and math.isfinite(x) and 0<=x<=4 for x in tone)):raise ValueError('档案颜色无效')
    sdf2.checked(data['brush'])
    return data

def scan(root):
    rows=[]
    bad=0
    if not root or not root.is_dir():return rows,bad
    for path in sorted(root.glob('*.di.json')):
        try:
            if path.is_symlink() or not path.is_file():continue
            rec=read(path)
            name=' · '.join(filter(None,(rec['actor'],rec['costume'])))
            rows.append((name,rec['fingerprint'],path))
        except (OSError,KeyError,ValueError,IndexError,TypeError,RecursionError):bad+=1
    return rows,bad

def match(ob,rows):
    key=fingerprint(ob)
    choices=[row for row in rows if row[1]==key]
    if not choices:return None,'未收录'
    if len(choices)>1:return None,'同一模型有多份档案，请手选'
    return choices[0][2],choices[0][0]

def apply_options(s,settings):
    for k in KEYS:
        if k not in settings:continue
        val=settings[k]
        prop=s.bl_rna.properties[k]
        ok=False
        if getattr(prop,'is_array',False):
            ok=isinstance(val,list) and len(val)==prop.array_length and all(type(x) in (int,float) and math.isfinite(x) for x in val)
        elif prop.type=='ENUM':ok=isinstance(val,str) and val in prop.enum_items.keys()
        elif prop.type=='FLOAT':ok=type(val) in (int,float) and math.isfinite(val)
        elif prop.type=='INT':ok=type(val)==int
        elif prop.type=='BOOLEAN':ok=type(val)==bool
        elif prop.type=='STRING':ok=isinstance(val,str) and len(val)<256
        if not ok:raise ValueError('非法角色参数 · '+k)
        setattr(s,k,val)

def install(context,reporter,ob,record,keep=False):
    if not convert.eligible(ob) or not ob.select_get():raise ValueError('请选中可编辑的角色网格')
    if fingerprint(ob)!=record['fingerprint'] or len(record['slots'])!=len(ob.material_slots):
        raise ValueError('模型或服装与该档案不符，已保留原材质')
    s=context.scene.dawn_ink
    before=values(s)
    old_refs={k:getattr(s,k) for k in (*IMAGES,'bangs_object','category','scope','use_template')}
    from . import alloy
    ok=False
    try:
        alloy.overrides[ob]=alloy.read(ob,record)
        for k in ('trace_mode','trace_bias','trace_mix','trace_span','trace_gain','pixel_grid','pixel_height','sprite_colors','sprite_face','sprite_ink','sprite_ink_color','sprite_stable'):
            if k not in record['settings']:s.property_unset(k)
        apply_options(s,record['settings'])
        for key in IMAGES:setattr(s,key,read_image(record['maps'].get(key)))
        # Never silently bind a different actor's bangs in a multi-character shot.
        s.bangs_object=None
        if record['fringe']:
            candidates=[o for o in context.scene.objects if o.type=='MESH' and o!=ob and
                        normalized(o.name)==normalized(record['fringe']) and
                        ((ob.find_armature() and ob.find_armature()==o.find_armature()) or
                         (not ob.find_armature() and o.name==record['fringe']))]
            if len(candidates)!=1:raise ValueError('请先补齐同一角色的独立发片 · '+record['fringe'])
            s.bangs_object=candidates[0]
        s.category='AUTO'
        s.scope='ALL'
        s.use_template=False
        sdf2.overrides[ob]=record['brush']
        convert.profile_roles[ob]=record['slots']
        with context.temp_override(active_object=ob,object=ob,selected_objects=[ob],selected_editable_objects=[ob]):
            status=operators.execute_change(reporter,context)
        if status!={'FINISHED'}:raise ValueError('当前角色未套用成功')
        from . import cast
        if record.get('face_tint_live'):
            for socket in cast.tint_nodes(ob):socket.default_value=record['face_tint_live']
        ok=True
    finally:
        alloy.overrides.pop(ob,None)
        sdf2.overrides.pop(ob,None)
        convert.profile_roles.pop(ob,None)
        if not keep or not ok:apply_options(s,before)
        for key,val in old_refs.items():
            if key in {'category','scope','use_template'} or not keep or not ok:setattr(s,key,val)

class DAWNINK_PG_profile(bpy.types.PropertyGroup):
    name:bpy.props.StringProperty()
    file:bpy.props.StringProperty()
    signature:bpy.props.StringProperty()

def refresh(s,focus=None):
    rows,bad=scan(folder(s))
    s.library_rows.clear()
    index=0
    for i,(name,sig,path) in enumerate(rows):
        row=s.library_rows.add()
        row.name=name
        row.file=path.name
        row.signature=sig
        if path==focus:index=i
    s.library_index=index
    return len(rows),bad

def selected(s):
    return s.library_rows[s.library_index] if 0<=s.library_index<len(s.library_rows) else None

def selected_path(s):
    row=selected(s)
    if not row:raise ValueError('请先刷新列表，选一份角色档案')
    root=folder(s)
    path=root/row.file
    if path.resolve().parent!=root or path.is_symlink() or not path.is_file() or not path.name.endswith('.di.json'):
        raise ValueError('请重新刷新角色库')
    return path

class DAWNINK_OT_profile(bpy.types.Operator):
    """档案按网格、材质和贴图匹配。保留现场灯具，合成效果需要在主面板更新"""
    bl_idname='dawn_ink.profile'
    bl_label='角色档案库'
    bl_options={'REGISTER','UNDO'}
    action:bpy.props.EnumProperty(items=[('SAVE','另存档案','只新增，绝不覆盖已有档案'),('LOAD','套用档案','只套用当前活动角色'),
        ('REFRESH','刷新','列出当前目录档案'),('FIND','识别角色','定位与选中角色匹配的档案'),('MATCH','自动匹配选择','为选中网格套用各自唯一匹配的档案')])
    def execute(self,context):
        s=context.scene.dawn_ink
        ob=context.active_object
        try:
            if self.action=='REFRESH':
                count,bad=refresh(s)
                self.report({'INFO'},'可用档案 %d · 跳过 %d'%(count,bad))
            elif self.action=='SAVE':
                path=save(ob,s)
                refresh(s,path)
                self.report({'INFO'},'已另存 · '+path.name)
            elif self.action=='FIND':
                if not convert.eligible(ob):raise ValueError('请先选中一个角色网格')
                rows,_=scan(folder(s))
                path,label=match(ob,rows)
                refresh(s,path)
                if not path:raise ValueError(label)
                self.report({'INFO'},'识别到 · '+label)
            elif self.action=='LOAD':
                rec=read(selected_path(s))
                install(context,self,ob,rec,True)
                s.profile_name=rec['actor']
                s.profile_costume=rec['costume']
                self.report({'INFO'},'已套用 · '+rec['actor']+' '+rec['costume'])
            else:
                rows,_=scan(folder(s))
                count=skip=0
                reasons=[]
                for item in list(context.selected_objects):
                    if not convert.eligible(item):continue
                    try:
                        path,label=match(item,rows)
                        if not path:raise ValueError(label)
                        install(context,self,item,read(path))
                        count+=1
                    except Exception as exc:
                        skip+=1
                        reasons.append(item.name+' · '+str(exc))
                if not count:raise ValueError(reasons[0] if reasons else '请选择角色网格')
                self.report({'INFO'},'已匹配 %d · 跳过 %d  '%(count,skip)+' / '.join(reasons[:2]))
            return {'FINISHED'}
        except Exception as exc:
            self.report({'WARNING'},'角色库 · '+str(exc))
            return {'CANCELLED'}

classes=(DAWNINK_OT_profile,)
