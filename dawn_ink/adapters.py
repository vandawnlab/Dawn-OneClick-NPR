# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface adapters. Only replace shader links on the supplied local copy.

Traverse structural shader operators, never descend into a user's shared group
or a Shader to RGB texture subgraph. Preserve the original BxDF for secondary
rays. Even an unsupported leaf of a Mix/Add remains connected exactly as-is.
"""
import bpy

SURFACES = {'BSDF_PRINCIPLED','BSDF_DIFFUSE','BSDF_TOON','BSDF_GLOSSY',
            'BSDF_METALLIC','BSDF_REFRACTION','BSDF_GLASS','BSDF_TRANSLUCENT',
            'BSDF_SHEEN','BSDF_HAIR','BSDF_HAIR_PRINCIPLED',
            'SUBSURFACE_SCATTERING','EMISSION'}
GLASS = {'BSDF_GLASS','BSDF_REFRACTION'}
STRUCTURAL = {'MIX_SHADER','ADD_SHADER','REROUTE'}


def _roots(mat):
    # Blender can mark only one output "active" even when the other engine
    # resolves to a different, fully functional output. Ask each engine.
    roots=[]
    for target in ('CYCLES','EEVEE','ALL'):
        node=mat.node_tree.get_output_node(target)
        if node and not node.mute and node not in roots:
            roots.append(node)
    return roots


def _source(sock):
    if sock and sock.is_linked:
        link = next((l for l in sock.links if l.is_valid and not l.is_muted),None)
        if link:
            return link.from_socket
    return None


def _walk(mat):
    """Yield (surface leaf output, target socket), once per distinct link."""
    todo=[out.inputs['Surface'] for out in _roots(mat)]
    seen=set()
    while todo:
        dest=todo.pop()
        if dest in seen:
            continue
        seen.add(dest)
        src=_source(dest)
        if src is None:
            continue
        node=src.node
        if node.type in STRUCTURAL and not node.mute:
            todo.extend(sock for sock in node.inputs if sock.type=='SHADER' or node.type=='REROUTE')
        else:
            yield src,dest


def _base(n):
    if n.type=='GROUP':
        from . import signals
        return signals.group_base(n)
    return next((i for i in n.inputs if i.enabled and i.name in {'Base Color','Color'}
                 and i.type=='RGBA'),None)


def _anim_paths(t):
    # Animated links are reused. Do not freeze a keyed literal at the current
    # frame by sampling the socket's default value into a new color node.
    a=t.animation_data
    if not a:
        return set()
    paths={f.data_path for f in a.drivers}
    actions={a.action} if a.action else set()
    for track in a.nla_tracks:
        strips=list(track.strips)
        while strips:
            st=strips.pop()
            if st.action:
                actions.add(st.action)
            strips.extend(getattr(st,'strips',()))
    for act in actions:
        for layer in act.layers:
            for strip in layer.strips:
                for bag in getattr(strip,'channelbags',()):
                    paths.update(f.data_path for f in bag.fcurves)
    return paths


def _kind(src,anim):
    n=src.node
    if n.type=='GROUP':
        from . import signals
        return '组底色分色' if signals.group_safe(src,anim) else '直通'
    if n.mute or src.type!='SHADER' or n.type not in SURFACES:
        return '直通'
    if not _base(n):
        return '直通'
    if anim and any(sock.path_from_id('default_value') in anim
                    for sock in n.inputs if sock.enabled and not sock.is_linked
                    and hasattr(sock,'default_value') and sock.name in {
                         'Base Color','Color','Alpha','Transmission Weight',
                         'Emission Color','Emission Strength','Strength'}):
        return '动态参数直通'
    if n.type in GLASS:
        return '透射'
    if n.type=='EMISSION':
        return '自发光'
    if n.type=='BSDF_PRINCIPLED':
        flags=[]
        if _transmission(n):
            flags.append('透射')
        if _emissive(n):
            flags.append('自发光')
        if _alpha(n):
            flags.append('透明')
        if flags:
            return ' / '.join(flags)
    return '分色'


def _alpha(n):
    a=n.inputs.get('Alpha')
    return a and (a.is_linked or a.default_value < .999999)


def _transmission(n):
    a=n.inputs.get('Transmission Weight')
    return a and (a.is_linked or a.default_value > .000001)


def _emissive(n):
    ec=n.inputs['Emission Color']
    es=n.inputs['Emission Strength']
    return (es.is_linked or es.default_value>.000001) and (
           ec.is_linked or max(ec.default_value[:3])>.000001)


def inspect(mat):
    """Return a representative shader for classification, root and skip reason.

    An unsupported surface is a valid pass-through if the material can be
    copied. A pure volume keeps its exact network. Never create an opaque
    surrogate surface in front of volume-only effects.
    """
    if mat is None:
        return None,None,None
    if mat.library or mat.override_library or not mat.is_editable:
        return None,None,'链接材质'
    if mat.is_grease_pencil or not mat.node_tree:
        return None,None,'特殊材质'
    roots=_roots(mat)
    if not roots:
        return None,None,'无有效输出'
    nodes=[s.node for s,_ in _walk(mat)]
    p=next((n for n in nodes if n.type=='BSDF_PRINCIPLED'),None)
    if p is None:
        p=next((n for n in nodes if n.type in SURFACES),None)
    if p is None and nodes and nodes[0].type!='GROUP':
        p=nodes[0]
    return p,roots[0],None


def _summary(mat,items):
    if not items:
        return '体积直通' if any(o.inputs['Volume'].is_linked for o in _roots(mat)) else '原图直通'
    kinds=set(kind for _,_,kind in items)
    styled={kind for kind in kinds if not kind.endswith('直通')}
    if not styled:
        return '动态参数直通' if '动态参数直通' in kinds else '原图直通'
    if len(items)>1:
        return '混合分色 · 部分直通' if len(styled)<len(kinds) else '混合分色'
    return next(iter(styled))


def _scan(mat):
    anim=_anim_paths(mat.node_tree)
    return [(src,dest,_kind(src,anim)) for src,dest in _walk(mat)]


def mode(mat):
    if mat is None:
        return '分色'
    if mat.is_grease_pencil or not mat.node_tree:
        return '原图直通'
    return _summary(mat,_scan(mat))


def shell_safe(mat):
    if mat is None:
        return True
    p,out,error=inspect(mat)
    if error or not p or len(_roots(mat))!=1 or out.inputs['Volume'].is_linked:
        return False
    src=_source(out.inputs['Surface'])
    return bool(src and src.node==p and p.type in {
        'BSDF_PRINCIPLED','BSDF_DIFFUSE','BSDF_GLOSSY','BSDF_METALLIC',
        'BSDF_TOON','BSDF_SHEEN','SUBSURFACE_SCATTERING'
    } and _kind(src,_anim_paths(mat.node_tree))=='分色')


def _read(inp):
    src=_source(inp)
    if src is not None:
        return src
    if inp.type=='RGBA':
        return tuple(inp.default_value)
    return inp.default_value


def _put(t,sock,value):
    if isinstance(value,bpy.types.NodeSocket):
        t.links.new(value,sock)
    else:
        sock.default_value=value


def _branch(t,source,tree,category,s,make_color,x,y,path):
    n=source.node
    def node(name,col,row,title):
        v=t.nodes.new('ShaderNode'+name)
        v.location=(x+col*230,y-row*240)
        v.label=title
        return v
    def mix(factor,a,b,col,row,label):
        m=node('MixShader',col,row,label)
        _put(t,m.inputs[0],factor)
        _put(t,m.inputs[1],a)
        _put(t,m.inputs[2],b)
        return m.outputs[0]
    base=_read(_base(n))
    color=make_color(t,base,tree,category,s,x,y)
    literal_light=n.type=='EMISSION'
    pbr=n.type=='BSDF_PRINCIPLED'
    if pbr and _emissive(n):
        # Emission color times strength can exceed 1, e.g. neon signage.
        # Vector Math and unclamped addition preserve HDR, unlike a ramp.
        scale=node('VectorMath',1,1,'自发光亮度')
        scale.operation='SCALE'
        glow=_read(n.inputs['Emission Color'])
        _put(t,scale.inputs[0],glow if isinstance(glow,bpy.types.NodeSocket) else glow[:3])
        _put(t,scale.inputs['Scale'],_read(n.inputs['Emission Strength']))
        add=node('MixRGB',2,0,'叠加原发光')
        add.blend_type='ADD'
        add.use_clamp=False
        add.inputs[0].default_value=1.
        _put(t,add.inputs[1],color)
        _put(t,add.inputs[2],scale.outputs[0])
        color=add.outputs[0]
    if literal_light:
        # A lamp should not become as dark as its unlit housing.
        keep=node('MixRGB',2,0,'自发光保色')
        keep.inputs[0].default_value=.13
        _put(t,keep.inputs[1],base)
        _put(t,keep.inputs[2],color)
        color=keep.outputs[0]
    emi=node('Emission',3,0,'分色输出')
    _put(t,emi.inputs['Color'],color)
    if literal_light:
        _put(t,emi.inputs['Strength'],_read(n.inputs['Strength']))
    result=emi.outputs[0]
    if n.type=='GROUP':
        from . import signals
        alpha=signals.socket(n,signals.ALPHA,'VALUE')
        if alpha and (alpha.is_linked or alpha.default_value<.999):
            tr=node('BsdfTransparent',3,1,'组透明层')
            result=mix(_read(alpha),tr.outputs[0],result,4,0,'保留组 Alpha')
    if pbr and _alpha(n):
        tr=node('BsdfTransparent',3,1,'贴图透明层')
        result=mix(_read(n.inputs['Alpha']),tr.outputs[0],result,4,0,'保留 Alpha')
    if n.type in GLASS or (pbr and _transmission(n)):
        # Linear blend between physical transmission and a stylised surface.
        # The Principled original already includes alpha. Mixing the masked
        # result *after* this step would apply that alpha a second time.
        fac=getattr(s,'glass_mix',.18)
        if pbr:
            weight=node('Math',4,1,'按原透射权重混合')
            weight.operation='MULTIPLY_ADD'
            weight.use_clamp=True
            _put(t,weight.inputs[0],_read(n.inputs['Transmission Weight']))
            weight.inputs[1].default_value=fac-1.
            weight.inputs[2].default_value=1.
            fac=weight.outputs[0]
        result=mix(fac,source,result,5,0,'保留折射与反射')
    # Mix AFTER the original transparency. Each branch already owns its
    # opacity, transmission, normal, displacement and any keyed material data.
    from . import hybrid
    fac=hybrid.amount(category,s)
    if fac and not literal_light:
        result=hybrid.camera_mix(t,result,source,fac,x+1380,y,category=='FACE' and s.mmd_face and s.center_guard)
    return mix(path,source,result,7,0,'仅相机分色')


def connect(mat,tree,category,s,make_color):
    """Connect the camera variants of known leaves. No source groups edited."""
    t=mat.node_tree
    items=_scan(mat)
    summary=_summary(mat,items)
    if not any(not k.endswith('直通') for _,_,k in items):
        return summary
    roots=_roots(mat)
    x=max(n.location_absolute.x+n.width for n in t.nodes)+120
    y=max(o.location_absolute.y for o in roots)
    lp=t.nodes.new('ShaderNodeLightPath')
    lp.location=(x+1150,y+440)
    lp.label='保留间接光材质'
    prepared={}
    for src,dest,kind in items:
        if kind.endswith('直通'):
            continue
        if src not in prepared:
            prepared[src]=_branch(t,src,tree,category,s,make_color,x,y-640*len(prepared),
                                  lp.outputs['Is Camera Ray'])
        t.links.new(prepared[src],dest)
    for i,out in enumerate(roots):
        if not out.parent:
            out.location=(x+2050,y-i*370)
    return summary
