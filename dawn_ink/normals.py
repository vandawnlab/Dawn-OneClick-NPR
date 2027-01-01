# SPDX-License-Identifier: GPL-3.0-or-later
"""Feed evaluated, smoothly changing lighting normals to the shader only.
Never edit source normals, write source attributes, or apply modifiers.
"""
from collections import defaultdict
import bpy
from .shaders import new

MARK='_dawn_ink_normals_2'
FACE='di_face_proxy_02'
SOFT='di_smooth_proxy_02'
CANDIDATES={'HAIR','SKIN','CLOTH','SILK','FUR','STOCKING','LACE','FEATHER','LEATHER'}
def modifier(ob):
    return next((m for m in ob.modifiers if m.type=='NODES' and m.node_group and
                 m.node_group.get(MARK)=='DI.2'),None)

def build(indices,s,want_smooth,ob,hairs,frame,eye,external=(),bridge=None):
    tree=bpy.data.node_groups.new('Dawn Ink · 受光法线','GeometryNodeTree')
    try:
        tree[MARK]='DI.2'
        tree.is_modifier=True
        tree.interface.new_socket(name='几何',in_out='INPUT',socket_type='NodeSocketGeometry')
        tree.interface.new_socket(name='几何',in_out='OUTPUT',socket_type='NodeSocketGeometry')
        def node(typ,x,y,title=''):
            return new(tree,typ,x,y,title)
        link=tree.links.new
        def vec(op,x,y,a,b=None,title=''):
            v=node('ShaderNodeVectorMath',x,y,title)
            v.operation=op
            link(a,v.inputs[0])
            if b is not None:
                slot=v.inputs['Scale'] if op=='SCALE' else v.inputs[1]
                if isinstance(b,bpy.types.NodeSocket):
                    link(b,slot)
                else:
                    slot.default_value=b
            return v.outputs[1 if op=='LENGTH' else 0]
        def store(src,x,y,name,field):
            st=node('GeometryNodeStoreNamedAttribute',x,y,'仅渲染时使用')
            st.domain='POINT'
            st.data_type='FLOAT_VECTOR'
            link(src,st.inputs['Geometry'])
            st.inputs['Name'].default_value=name
            link(field,st.inputs['Value'])
            return st.outputs['Geometry']
        src=node('NodeGroupInput',-1260,645).outputs[0]
        geo=src
        n=node('GeometryNodeInputNormal',-750,-500).outputs['Normal']
        if indices:
            # Sample the largest face part on the posed mesh, avoiding the eyes and decals.
            idx=node('GeometryNodeInputMaterialIndex',-1270,160).outputs[0]
            cmp=node('ShaderNodeMath',-1070,220,'脸部主材质槽')
            cmp.operation='COMPARE'
            link(idx,cmp.inputs[0])
            cmp.inputs[1].default_value=indices[0]
            cmp.inputs[2].default_value=.001
            sel=cmp.outputs[0]
            pos=node('GeometryNodeInputPosition',-1030,-80).outputs[0]
            def stat(value,x,y,label):
                v=node('GeometryNodeAttributeStatistic',x,y,label)
                v.data_type='FLOAT_VECTOR'
                v.domain='FACE'
                link(src,v.inputs['Geometry'])
                link(sel,v.inputs['Selection'])
                link(value,v.inputs['Attribute'])
                return v.outputs
            bounds=stat(pos,-720,470,'随形变更新的脸部范围')
            normals=stat(n,-505,-180,'面部整体朝向')
            mid=vec('SCALE',-260,480,vec('ADD',-495,465,bounds['Min'],bounds['Max']),.5)
            radius=vec('LENGTH',-265,245,bounds['Range'])
            origin=vec('SUBTRACT',-55,455,pos,mid,'忽略局部凹陷')
            # This vanishes for a complete sphere, and shifts the centre behind a cut-open face.
            depth=vec('SCALE',-50,60,vec('SCALE',-265,-25,normals['Mean'],.206),radius,'向后拟合')
            rel=vec('ADD',165,455,origin,depth)
            ellipsoid=vec('MULTIPLY',380,455,rel,(1.,.96,.64),'压低下颌杂影')
            v=vec('NORMALIZE',590,455,ellipsoid)
            geo=store(geo,810,665,FACE,v)
            from . import headframe
            geo=headframe.attach(tree,geo,indices,hairs,s,ob,frame,sel,eye,external)
            tree['_di_head_slot']=indices[0]
            tree['_di_tracking']='多点头部锚定' if tree.get('_di_anchors') else ('头部锚点' if frame else '局部坐标')
            tree['_di_cast']=bool(s.bangs and (hairs or external or s.bangs_group or s.bangs_object) and ob!=s.bangs_object)
        elif bridge:
            from . import headframe,crown
            import json
            anchors=(bridge['ids'],bridge['r'],bridge['f'])
            geo=headframe.attach(tree,geo,(),bridge['slots'],s,ob,anchors,True,crown=bridge)
            tree[crown.TAG]=json.dumps(bridge,separators=(',',':'))
            tree['_di_tracking']='同骨架 · 发片锚点'
        if want_smooth:
            blur=node('GeometryNodeBlurAttribute',380,-200,'按顶点邻接平滑')
            blur.data_type='FLOAT_VECTOR'
            link(n,blur.inputs['Value'])
            blur.inputs['Iterations'].default_value=4
            blur.inputs['Weight'].default_value=1.
            geo=store(geo,1050,665,SOFT,vec('NORMALIZE',595,-185,blur.outputs['Value']))
        end=node('NodeGroupOutput',1290,665)
        link(geo,end.inputs[0])
        return tree
    except Exception:
        bpy.data.node_groups.remove(tree)
        raise

def synchronize(plan,s,restore,fitted=None):
    """Update once per object, tracking the full set of effective slot roles.
    Defer removal of an obsolete modifier until all materials have committed.
    """
    fitted=fitted or {}
    by_obj=defaultdict(dict)
    for it in plan:
        by_obj[it.obj][it.idx]=None if restore else it.role
    cache={}
    edits=[]
    remove=[]
    from . import convert,outline,headframe,profiles,overlays,crown
    bridges=crown.partners(by_obj,s) if not restore else {}
    try:
        for ob,changes in by_obj.items():
            old=modifier(ob)
            # Other slots keep their existing shader and its proxy requirements,
            # independently of the controls being edited for the active slot.
            faces=[i for i,r in changes.items() if r=='FACE' and s.mmd_face]
            do_soft=bool(s.smoothing>0 and any(r in CANDIDATES for r in changes.values()) and
                         (len(ob.material_slots)>1 or 'HAIR' in changes.values() or s.smooth_single))
            for idx,sl in enumerate(ob.material_slots):
                if idx not in changes and convert.managed(sl.material) and sl.material.node_tree:
                    required={a.attribute_name for n in sl.material.node_tree.nodes
                              if n.type=='GROUP' and n.node_tree for a in n.node_tree.nodes
                              if a.type=='ATTRIBUTE'}
                    if FACE in required:
                        faces.append(idx)
                    if SOFT in required:
                        do_soft=True
            bridge=bridges.get(ob)
            if not bridge and old and not restore and s.hair_v2 and not faces and s.scope=='SLOT':
                bridge=crown.previous(ob,old.node_group,s)
            if not faces and not do_soft and not bridge:
                if old:
                    remove.append((ob,old))
                continue
            if faces:
                weights={i:0 for i in faces}
                for poly in ob.data.polygons:
                    i=poly.material_index
                    if i in weights:
                        weights[i]+=1
                faces=sorted((k for k in faces if weights[k]),key=lambda k:weights[k],reverse=True)
            hairs=[i for i,r in changes.items() if r=='HAIR']
            eyes=[i for i,r in changes.items() if r=='EYE']
            if faces:
                for i,sl in enumerate(ob.material_slots):
                    if i in changes:continue
                    m=sl.material
                    if not m:continue
                    if convert.managed(m):role=m.get(convert.ROLE)
                    else:role=profiles.classify(ob,m,convert.inspect(m)[0])
                    if role=='HAIR':hairs.append(i)
                    if role=='EYE':eyes.append(i)
            inherited=bool(faces and old and not any(i in changes for i in faces))
            external=()
            if faces:
                used={p.material_index for p in ob.data.polygons}
                hairs=[i for i in hairs if i in used]
                if not hairs and s.bangs and s.bangs_rig and not (s.bangs_object or s.bangs_group.strip()):
                    from . import autohair
                    external=autohair.find(ob,faces[0],by_obj,s)
                    if old and s.scope=='SLOT' and not external:
                        prev=old.node_group
                        part=[]
                        for k in range(prev.get('_di_external_count',0)):
                            other=prev.get('_di_hair_source_'+str(k))
                            slots=tuple(prev.get('_di_hair_slots_'+str(k),()))
                            if other and slots and autohair.owner(other)==autohair.owner(ob) and autohair.independent(other,ob):
                                part.append((other,slots))
                        external=tuple(part)
            frame=headframe.landmarks(ob,faces[0],s) if faces else None
            eye=eyes[0] if eyes and faces else -1
            fit=fitted.get(ob)
            if fit and fit['eye']>=0:eye=fit['eye']
            key=(tuple(faces),do_soft,tuple(hairs),frame,ob==s.bangs_object,eye,ob if fit or inherited or bridge else None,external)
            if key not in cache:
                cache[key]=build(faces,s,do_soft,ob,hairs,frame,eye,external,bridge if not faces else None)
            if faces:cache[key]['_di_mode']={'FIT':'内置 SDF 回退','PROXY':'柔和法线','MAP':'自定义 UV','PROJECT':'自定义正投影','AUTO':'内置 SDF'}[s.sdf_mode]
            if fit:
                g=cache[key]
                if s.sdf_mode=='FIT':
                    g['_di_fit']=fit['signature']
                    g['_di_nose_y']=fit['ny']
                    g['_di_sdf_image']=fit['image']
                g['_di_fit_slot']=fit['slot']
                from . import bank
                bank.remember(g,s)
                if s.sdf_mode=='FIT':g['_di_mode']='角色 SDF 2.0' if s.sdf_dual else '角色 SDF'
            elif inherited:
                # Material-only edits on clothing/hair must not erase the
                # still-active face image, its export route or its mode label.
                for name in ('_di_fit','_di_nose_y','_di_sdf_image','_di_mode','_di_fit_slot','_di_snapshot','_di_ref_hair_image','_di_ref_sdf_image','_di_ref_trace_guide','_di_bangs_ref'):
                    if name in old.node_group:cache[key][name]=old.node_group[name]
            if old:
                edits.append((ob,old,old.node_group))
                mod=old
            else:
                mod=ob.modifiers.new('Dawn Ink · 柔化受光','NODES')
                edits.append((ob,mod,None))
            mod.node_group=cache[key]
            mod.show_expanded=False
            if faces or bridge:
                # Sample the deformed head before our shell and overlay change vertex order.
                dest=min([ob.modifiers.find(m.name) for m in (mod,outline.modifier(ob),overlays.mod_for(ob)) if m])
                here=ob.modifiers.find(mod.name)
                if here>dest:ob.modifiers.move(here,dest)
        return edits,remove
    except Exception:
        outline.rollback(edits)
        raise
