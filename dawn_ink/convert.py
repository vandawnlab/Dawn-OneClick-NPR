# SPDX-License-Identifier: GPL-3.0-or-later
"""Plan changes before editing. Store source ID, never look up a material by name."""
import bpy
from collections import Counter
from typing import NamedTuple
from . import profiles, shaders, adapters

MARK = '_dawn_ink_v1'
SOURCE = '_di_original'
ORIGIN = '_di_link'
ROLE = '_di_role'
BACKUP = '_di_inactive_object'

profile_roles={}

class Slot(NamedTuple):
    obj: object
    idx: int
    old: object
    link: str
    src: object
    origin: str
    role: str
    pinned: bool=False
    sample: bool=False
    reason: str=''

def managed(m):
    return m is not None and m.get(MARK) == 'DawnInk.1' and m.get(ORIGIN) in {'NONE','DATA','OBJECT'}

def inspect(m):
    if m is None:
        return None,None,None
    if m.library or m.override_library or not m.is_editable:
        return None,None,'链接材质'
    if m.is_grease_pencil or not m.node_tree:
        return None,None,'特殊材质'
    t = m.node_tree
    active = [n for n in t.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output]
    if len(active)!=1 or active[0].target != 'ALL':
        return adapters.inspect(m)
    out = active[0]
    f=out.inputs['Surface']
    p = f.links[0].from_node if f.is_linked else None
    if (p and p.type=='GROUP' and p.node_tree and not p.mute
            and p.node_tree.name.split('.')[0]=='MMDShaderDev'
            and f.links[0].from_socket.name=='Shader'
            and all(p.outputs.get(key) for key in ('Shader','Color','Alpha'))
            and all(p.inputs.get(key) for key in ('Base Tex','Diffuse Color','Alpha'))):
        # MMD Tools calculates its own cutouts, material opacity and culling.
        # The Color and Alpha sockets are consumed together in shaders.connect.
        return p,out,None
    return adapters.inspect(m)

def mode(m):
    p,out,why=inspect(m)
    if why:
        return why
    return 'MMD 分色' if p and p.type=='GROUP' else adapters.mode(m)

def eligible(o):
    return (o and o.type=='MESH' and o.is_editable and not o.library
            and not o.override_library and not o.data.is_editmode and not o.data.library)

def collect(context,restore=False,parts=None):
    s = context.scene.dawn_ink
    from . import assembly
    objects = (parts if parts is not None else [context.active_object] if s.scope=='SLOT' else
               context.visible_objects if s.scope=='VISIBLE' else assembly.scan(context))
    plan,skips,errors = [],Counter(),[]
    from .signals import Analyzer
    detector=Analyzer(objects) if not restore and s.smart_slots and s.category=='AUTO' else None
    for ob in objects:
        if s.scope=='VISIBLE' and ob.type!='MESH':
            continue
        if not eligible(ob) or (parts is None and s.scope=='SLOT' and not ob.select_get()):
            skips['非可编辑网格']+=1
            continue
        indices = [ob.active_material_index] if parts is None and s.scope=='SLOT' else range(max(1,len(ob.material_slots)))
        for i in indices:
            if not ob.material_slots and ob.data.users>1:
                skips['共享无槽网格']+=1
                continue
            slot = ob.material_slots[i] if ob.material_slots else None
            cur,link = (slot.material,slot.link) if slot else (None,'NONE')
            if managed(cur):
                origin = cur[ORIGIN]
                src = cur.get(SOURCE)
                if (link!='OBJECT' or (cur.get('_di_has_source') and not isinstance(src,bpy.types.Material))
                    or (origin in {'DATA','NONE'} and ob.data.materials[i]!=src)):
                    skips['原槽已改变']+=1
                    continue
            else:
                if restore:
                    continue
                src,origin = cur,link
            pinned=sample=False
            reason=''
            if restore:
                role = cur.get(ROLE,'GENERAL')
            else:
                p,_,reason = inspect(src)
                if reason:
                    skips[reason]+=1
                    if len(errors)<6:
                        errors.append(f'{ob.name} · {src.name} / {reason}')
                    continue
                if ob in profile_roles:
                    role,sample=profile_roles[ob][i]
                    pinned=True
                elif s.category!='AUTO':
                    role=s.category
                    pinned=s.scope=='SLOT'
                    sample=pinned and s.use_template
                elif (s.scope!='SLOT' and managed(cur) and cur.get('_di_pinned')
                      and cur.get(ROLE) in profiles.LOOKS):
                    role=cur[ROLE]
                    pinned=True
                    sample=bool(cur.get('_di_sample'))
                else:
                    role=profiles.classify(ob,src,p)
                    if detector:role,reason=detector.predict(ob,i,src,p,role)
            plan.append(Slot(ob,i,cur,link,src,origin,role,pinned,sample,reason or ('固定分类' if pinned else '材质分类')))
    if not restore and s.category=='AUTO' and s.mmd_face and s.scope!='SLOT':
        from . import facepatch
        plan=facepatch.reconcile(plan)
    return plan,skips,errors

def create(entry,tree,s):
    src,cat = entry.src,entry.role
    m = src.copy() if src and not entry.sample else bpy.data.materials.new('Dawn Ink')
    try:
        if m.asset_data:
            m.asset_clear()
        m.use_fake_user = False
        if entry.sample or (not src and (entry.pinned or cat!='GENERAL')):
            from . import swatches
            swatches.populate(m,cat)
            m['_di_swatch']=cat
        m['_di_sample']=entry.sample
        m.name = 'DI · '+profiles.LOOKS[cat].label.split(' · ')[1]+' / '+(src.name if src else '无材质')
        m[MARK] = 'DawnInk.1'
        m[ORIGIN] = entry.origin
        m[ROLE] = cat
        m['_di_reason']=entry.reason
        m['_di_pinned']=entry.pinned
        m['_di_has_source'] = bool(src)
        if src:
            m[SOURCE] = src
        p,out,err = inspect(m)
        if err:
            raise ValueError(err)
        if p and p.type=='GROUP' and p.node_tree and p.node_tree.name.split('.')[0]=='MMDShaderDev':
            m['_di_mode']='MMD 分色'
            # Preserve iris, lashes, line art and cutout materials. Only translucent
            # eye-shadow sheets need alpha blending instead of viewport dither.
            if s.auto_eyes and cat=='INK' and any(k in src.name.lower() for k in ('目影','眼影','eyeshade','eyeshadow','eye_shadow')):
                m.surface_render_method='BLENDED'
                m.use_transparency_overlap=False
                m['_di_shadow_alpha']=True
            shaders.connect(m,p,out,tree,cat,s)
        else:
            m['_di_mode']=adapters.connect(m,tree,cat,s,shaders.make_color)
        from . import alloy
        from . import atelier
        atelier.init(m,entry.old)
        if s.foil_zones and cat in alloy.ELIGIBLE:
            if entry.obj in alloy.overrides:
                choice,img,power=alloy.overrides[entry.obj].get(entry.idx,('AUTO',None,1.))
            else:
                choice,img,power=alloy.settings(entry.old)
            alloy.install(m,choice,img,power)
        return m
    except Exception:
        bpy.data.materials.remove(m)
        raise

def inactive(item):
    # A Blender DATA slot can retain a second, inactive OBJECT pointer. It is
    # only readable by switching link. Never run this during read-only scans.
    if item.origin!='DATA':
        return None
    if managed(item.old):
        return item.old.get(BACKUP)
    slot=item.obj.material_slots[item.idx]
    try:
        slot.link='OBJECT'
        return slot.material
    finally:
        slot.link='DATA'

def assign(ob,idx,link,mat,backup=None):
    if not ob.material_slots:
        if link=='NONE':
            return
        ob.data.materials.append(None)
    slot = ob.material_slots[idx]
    # Never assign to a DATA slot: the mesh can have unselected users.
    if link=='OBJECT':
        slot.link = 'OBJECT'
        slot.material = mat
    else:
        if slot.link=='OBJECT':
            slot.material = backup
            slot.link = 'DATA'
        if link=='NONE' and ob.data.users==1 and len(ob.material_slots)==1 and not ob.data.materials[0]:
            ob.data.materials.clear()

def change(plan,s,restore,fitted=None):
    from .workflow import drain
    return drain(change_steps(plan,s,restore,fitted))

def change_steps(plan,s,restore,fitted=None):
    # Build all materials first. Repeated names, object copies and multiple slots are safe.
    created,updates,done = {},[],[]
    fitted=fitted or {}
    characters={it.obj for it in plan if it.role in {'FACE','SKIN','HAIR','EYE','SCLERA','EXPRESSION'} or (it.src and it.src.node_tree and it.src.node_tree.nodes.get('mmd_shader'))}
    from . import alloy,assembly
    # A fresh comparison scene represents exactly one selected subject. Its loose
    # meshes may not have parents (e.g. exported armour). Only the controller
    # graph is shared. The material, zone controls and UV remain per slot.
    one_subject=bool(getattr(s,'id_data',None) and s.id_data.get('_di_board_token'))
    trees={}
    rigs={}
    bank=None
    try:
        if not restore and s.lighting=='MULTI':
            from . import studio
            bank=studio.build(s)
        from . import reflow
        recovered,report=({}, {}) if restore else reflow.prepare(plan,s)
        for number,item in enumerate(plan):
            backup=inactive(item)
            if restore:
                updates.append((item,item.origin,item.src,backup))
            else:
                kind=shaders.family(item.role,s)
                if kind in {'SOFT','HAIR'}:
                    from . import normals
                    if not normals.modifier(item.obj) or (s.smoothing==0 and kind!='HAIR'):
                        kind='HAIR_RAW' if kind=='HAIR' else 'BASE'
                if s.medium=='COMIC' and kind=='BASE' and item.role in profiles.ENV and item.obj not in characters:
                    kind='ENV_ART'
                fit=fitted.get(item.obj) if kind=='FACE' else None
                zoned=s.foil_zones and item.role in alloy.ELIGIBLE
                # A rigid assembly can have hundreds of material slots. Share only its
                # master driver trees. Keep the material instance and overrides per slot.
                owner=assembly.anchor(item.obj) if zoned and s.auto_parts and s.scope=='ALL' else item.obj
                if zoned and one_subject and s.scope=='ALL':owner=s.id_data
                if zoned and owner not in rigs:rigs[owner]=alloy.master(s)
                local=item.obj if (fit or kind in {'FACE','HAIR','HAIR_RAW','EYE'}) else (owner if zoned else None)
                group_key=(kind,local,zoned)
                trace=recovered.get((item.obj,item.idx)) if kind=='HAIR' else None
                group_key+=(trace[0] if trace else None,)
                if group_key not in trees:
                    if len(trees)<8 or number%16==0:
                        yield .61+.30*(number/max(1,len(plan))),'材质 %d/%d · %s'%(number+1,len(plan),item.src.name[:18] if item.src else '默认')
                    trees[group_key]=shaders.build(s,kind,fit,bank,rigs.get(owner) if zoned else None,trace)
                key = (item.obj,item.idx)
                if key not in created:
                    created[key] = create(item,trees[group_key],s)
                    if (item.obj,item.idx) in report:created[key]['_di_lock_status']=report[(item.obj,item.idx)]
                    if backup:
                        created[key][BACKUP]=backup
                updates.append((item,'OBJECT',created[key],backup))
        for item,link,mat,backup in updates:
            done.append((item,backup))
            assign(item.obj,item.idx,link,mat,backup)
    except Exception:
        for item,backup in reversed(done):
            assign(item.obj,item.idx,item.link,item.old,backup)
        for m in created.values():
            if not m.users:
                bpy.data.materials.remove(m)
        for tree in trees.values():
            if not tree.users:
                bpy.data.node_groups.remove(tree)
        raise
    # Fully unused previews follow Blender's regular orphan-data lifetime.
    # Do not purge, rename or unlink any previously existing datablock.
    return len({i.obj for i in plan})

def brief(skips):
    return '、'.join(f'{k} {v}' for k,v in skips.items())
