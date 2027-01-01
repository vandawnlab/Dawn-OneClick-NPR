# SPDX-License-Identifier: GPL-3.0-or-later
"""Read only explicit surface inputs. Never traverse a normal into a color guess."""
import re
import numpy as np

def key(s):
    return re.sub(r'[\s_.\-]+','',s.casefold())

BASE={'basecolor','basecolour','albedo','diffusecolor','diffusecolour','diffuse','mcolor','color','colour','base','底色','基础色','基础颜色','基本色','漫反射','固有色','主色','主贴图','主纹理','颜色','基色','ベースカラー'}
ALPHA={'opacity','alpha','不透明度','アルファ'}
def socket(n,labels,kind=None):
    if not n:return
    return next((s for s in n.inputs if s.enabled and (not kind or s.type==kind) and key(s.name) in labels),None)

def group_base(n):
    if n.type!='GROUP' or not n.node_tree or n.mute:return
    if n.node_tree.name.split('.')[0]=='MMDShaderDev':return
    candidates=[s for s in n.inputs if s.enabled and s.type=='RGBA' and key(s.name) in BASE]
    if len(candidates)!=1:return
    return candidates[0]

def link(s):
    if s and s.is_linked:return next((l.from_socket for l in s.links if l.is_valid and not l.is_muted),None)

def walk(sock,limit=24):
    """Trace just the actual upstream sockets. No coordinate or normal-map traversal."""
    stack=[sock]
    seen=set()
    while stack and len(seen)<limit:
        s=stack.pop()
        if s in seen or s is None:continue
        seen.add(s)
        frm=link(s)
        if not frm:continue
        n=frm.node
        if n.mute:continue
        yield n,frm
        if n.type in {'TEX_IMAGE','GROUP_INPUT','NORMAL_MAP','BSDF_PRINCIPLED','BUMP','TEX_COORD','UVMAP','SHADER_TO_RGB','GROUP'}:continue
        stack.extend(reversed([i for i in n.inputs if i.is_linked and i.enabled and i.type not in {'SHADER','VECTOR'} or n.type=='REROUTE' and i.is_linked]))

def group_safe(src,anim):
    """Accept only an exposed color that actually feeds a supported opaque shader.
    Keep keyed materials, glass, volumes and opaque private group logic untouched.
    """
    n=src.node
    base=group_base(n)
    if not base or src.type!='SHADER':return False
    nt=n.node_tree
    if nt.animation_data or any(s.path_from_id('default_value') in anim for s in n.inputs if hasattr(s,'default_value')):return False
    out=next((x for x in nt.nodes if x.type=='GROUP_OUTPUT' and x.is_active_output),None)
    if not out:return False
    active=next((i for i in out.inputs if i.identifier==src.identifier and i.is_linked),None)
    if not active:return False
    todo=[active];seen=set();shader=[];masks=[]
    while todo:
        leaf=link(todo.pop())
        if not leaf or leaf in seen:continue
        seen.add(leaf)
        if len(seen)>32:return False
        node=leaf.node
        if node.mute:return False
        typ=node.type
        if typ in {'MIX_SHADER','REROUTE'}:
            if typ=='MIX_SHADER':
                mask=node.inputs[0]
                if mask.is_linked:masks.append(mask)
            todo.extend(i for i in node.inputs if i.type=='SHADER' or typ=='REROUTE')
        elif typ=='BSDF_TRANSPARENT':
            if not socket(n,ALPHA,'VALUE'):return False
        elif typ in {'BSDF_PRINCIPLED','BSDF_DIFFUSE','BSDF_TOON'}:shader.append(node)
        else:return False
    if len(shader)!=1:return False
    node=shader[0]
    c=socket(node,BASE,'RGBA')
    if not c or not any(typ.type=='GROUP_INPUT' and sock.identifier==base.identifier for typ,sock in walk(c,90)):return False
    if node.type=='BSDF_PRINCIPLED':
        tr=node.inputs.get('Transmission Weight')
        if tr and (tr.is_linked or tr.default_value>.001):return False
        a=node.inputs.get('Alpha')
        if a:
            if a.is_linked:masks.append(a)
            elif a.default_value<.999:return False
    allowed=ALPHA|{'basealpha'}
    for mask in masks:
        f=link(mask)
        if not f or f.node.type!='GROUP_INPUT':return False
        inp=next((i for i in n.inputs if i.identifier==f.identifier),None)
        if not inp or key(inp.name) not in allowed:return False
        if key(inp.name)=='basealpha' and (inp.is_linked or inp.default_value<.999):return False
    return True

def surface(mat,node=None):
    if node:return node
    if not mat or not mat.node_tree:return
    from . import adapters
    return next((src.node for src,_ in adapters._walk(mat) if group_base(src.node)),None)

def base(n):
    if not n:return
    if n.type=='GROUP':
        if n.node_tree and n.node_tree.name.split('.')[0]=='MMDShaderDev':return n.inputs.get('Base Tex')
        return group_base(n)
    return socket(n,BASE,'RGBA')

def image_path(s):
    for n,frm in walk(s):
        if n.type!='TEX_IMAGE' or not n.image or n.image.source not in {'FILE','GENERATED'}:continue
        if n.projection!='FLAT':continue
        i=n.inputs.get('Vector')
        uv=''
        if i and i.is_linked:
            sender=link(i)
            if not sender:continue
            if sender.node.type=='UVMAP':uv=sender.node.uv_map
            elif sender.node.type=='TEX_COORD' and sender.name=='UV':pass
            elif sender.node.type=='GROUP' and sender.name=='Base UV':pass
            else:continue
        return (n.image,uv)

def packed(s):
    src=link(s)
    if not src:return
    chan=None
    for _ in range(7):
        n=src.node
        if n.mute:return
        if n.type=='TEX_IMAGE' and n.image:
            if src.name=='Alpha':chan=3
            tex=image_path(s)
            if tex:return (*tex,chan)
            return
        if n.type=='REROUTE':src=link(n.inputs[0])
        elif n.type in {'SEPARATE_COLOR','SEPRGB','SEPXYZ'}:
            if getattr(n,'mode','RGB')!='RGB':return
            chan=list(n.outputs).index(src)
            src=link(n.inputs[0])
        else:return
        if src is None:return

METAL={'metallic','metalness','metal','金属','金属度','金属基底','金属宝石','金属感','メタリック'}
ROUGH={'roughness','rough','粗糙度','合金粗糙度'}
TRANS={'transmission','transmissionweight','透射','透射权重'}
LIGHT={'emissionstrength','emissivestrength','发光强度','灯芯强度','自发光强度'}
SKIN={'subsurfaceweight','subsurface','次表面权重'}
SHEEN={'sheenweight','sheen','绒光权重'}

def read(seq,field,width,dtype):
    x=np.empty(len(seq)*width,dtype)
    seq.foreach_get(field,x)
    return x.reshape(-1,width)if width>1 else x

def rig_features(rig):
    if not rig:return False
    names={' '.join(re.split(r'[_: .\-]+',b.name.lower())).strip() for b in rig.data.bones}
    a=' '.join(names)
    return (any(k in a for k in ['上半身','spine','胸椎','chest']) and
            any(k in a for k in ['腕','leftarm','upperarm','upper arm','手首','hand','shoulder']) and
            any(k in a for k in ['足首','ひざ','leg','thigh','foot','大腿']) and
            any(k in a for k in ['頭','头','head','首','neck']))

def domain(objects,human):
    """Context for polysemous labels. Never infer an entire scene from one object."""
    if human:return 'PERSON'
    from . import profiles
    from . import bank
    tags=set()
    for ob in objects:
        tags.update(profiles._tokenize(ob.name))
        for m in {s.material for s in ob.material_slots if s.material}:
            origin=bank.origin(m)
            if origin:tags.update(profiles._tokenize(origin.name))
    vehicle={'tyre','tire','tires','wheel','wheels','wiper','windshield','windscreen','chassis','exhaust','bonnet',
        'headlight','bumper','taillight','fender','grille','caliper','steering','brake','dashboard','车漆','轮胎','车灯','车轮','底盘','挡风玻璃','方向盘'}
    if len(tags&vehicle)>=2 or tags&{'automotive','motorcycle','carbody','carpaint','tyre','windshield','轮胎','车漆','车身','汽车'}:return 'VEHICLE'
    if tags&{'saddle','hoof','hooves','horsehair','鬃毛','马鞍','马蹄'}:return 'ANIMAL'
    if len(tags&{'roof','wall','eaves','brick','facade','window','column','gable','timber','cornice','墙','屋顶','梁柱','瓦片'})>=2:return 'BUILDING'
    return ''

def contextual(kind,ob,mat,initial):
    from . import profiles
    toks=profiles._tokenize(mat.name)
    if kind=='VEHICLE':
        # Terms like Body, Frame, Skin, Arch and Disc Hat are not anatomical
        # or architectural signals on a vehicle.
        if toks&{'tyre','rubber','tread','tire','sidewall','seal','gasket','轮胎','橡胶'}:return 'PLASTIC','车辆弹性件'
        if toks&{'windscreen','windshield','window','挡风玻璃'}:return 'GLASS','车辆玻璃'
        if toks&{'paint','coat','bodywork','carpaint','carbody','chassis','door','caliper','spring','grille','pedal','reflector','disc','车漆','车身','底盘'}:return 'METAL','车辆金属与烤漆'
        if toks&{'carpet','headliner','seatbelt','地毯','顶棚'}:return 'CLOTH','车辆内饰'
        if toks&{'trim','dashboard','frit','wiper','console','visor','speaker','bezel','carbon','baffle','handle','case','grip','仪表台'}:return 'PLASTIC','车辆硬质内饰'
        if initial in {'BUILDING','SKIN','FACE','EYE','HAIR','TEETH','MOUTH','SCLERA'}:return 'PROP','车辆部件'
    elif kind=='ANIMAL':
        if toks&{'coat','horsehair','mane','tail','fur','毛皮','尾毛','鬃毛'}:return 'FUR','动物毛发'
        if toks&{'saddle','reins','bridle','鞍革','缰绳'}:return 'LEATHER','鞍具与缰绳'
    if toks&{'cedar','pinewood','oak','maple','birchwood','walnut','mahogany','teak','plywood','lumber','木材','杉木','榉木','榆木'}:
        return 'WOOD','木材种类'
    if kind=='BUILDING':
        if toks&{'roof','eaves','facade','column','gable','瓦片','门窗','屋瓦'}:return 'BUILDING','建筑构件'
        if toks&{'brass','bronze','gilt','cast','casting','铁件','铜饰'}:return 'METAL','铸件与金属'
    return None

class Analyzer:
    """Short-lived per operation cache. No image or RNA survives an operator."""
    def __init__(self,parts):
        from . import assembly
        self.fields={};self.units={};self.geom={};self.groups={};self.anatomy={}
        self.rigged={}
        for ob in parts:
            if ob and ob.type=='MESH':
                h=assembly.anchor(ob)
                self.groups.setdefault(h,[]).append(ob)
                self.units[ob]=h
        self.bounds={};self.kinds={}
        for h,objects in self.groups.items():
            lo,hi=assembly.bounds(objects)
            self.bounds[h]=np.array(lo),np.array(hi)
            self.rigged[h]=rig_features(h)if h.type=='ARMATURE' else False
            self.kinds[h]=domain(objects,self.rigged[h])

    def geometry(self,ob):
        if ob in self.geom:return self.geom[ob]
        me=ob.data
        if not me.polygons or len(me.vertices)>1800000 or len(me.loops)>8500000:return {}
        co=read(me.vertices,'co',3,np.float32)
        m=np.asarray(ob.matrix_world)
        out={}
        tri=read(me.loop_triangles,'vertices',3,np.int32)
        idx=read(me.loop_triangles,'material_index',1,np.int32)
        corners=read(me.loop_triangles,'loops',3,np.int32)
        if not len(idx):return out
        ids=np.argsort(idx,kind='stable')
        keys,first,count=np.unique(idx[ids],return_index=True,return_counts=True)
        for k,start,n in zip(keys,first,count):
            q=ids[start:start+n:max(1,int(n)//420)]
            xyz=co[tri[q].ravel()]@m[:3,:3].T+m[:3,3]
            out[int(k)]=(xyz,corners[q])
        self.geom[ob]=out
        return out

    def field(self,img):
        if img in self.fields:return self.fields[img]
        result=None
        try:
            w,h=img.size
            if 0<w*h<=16777216 and len(img.pixels)==4*w*h:
                v=np.empty(w*h*4,np.float32)
                img.pixels.foreach_get(v)
                result=v.reshape(h,w,4)[::max(1,(h+511)//512),::max(1,(w+511)//512)].copy()
                if not np.isfinite(result).all():result=None
        except (MemoryError,RuntimeError,ValueError,ReferenceError):pass
        if len(self.fields)>=8:self.fields.pop(next(iter(self.fields)))
        self.fields[img]=result
        return result

    def sample(self,ob,k,image,uv):
        x=self.field(image)
        if x is None:return
        tri=self.geometry(ob).get(k)
        if tri is None:return
        layer=ob.data.uv_layers.get(uv)if uv else ob.data.uv_layers.active
        if not layer:return
        tag=(ob,layer.name)
        if tag not in self.geom:self.geom[tag]=read(layer.uv,'vector',2,np.float32)
        coords=self.geom[tag][tri[1]].mean(axis=1)
        if not len(coords) or not np.isfinite(coords).all():return
        h,w=x.shape[:2]
        xy=np.floor((coords%1.)*[w,h]).astype('int32')
        return x[xy[:,1]%h,xy[:,0]%w]

    def predict(self,ob,k,mat,node,initial):
        from . import profiles
        if not mat:return initial,'无原材质'
        if mat.get('_di_swatch') in profiles.LOOKS:return initial,'内置样本'
        kind=self.kinds.get(self.units.get(ob),'')
        context=contextual(kind,ob,mat,initial)
        src=getattr(mat,'mmd_material',None) if node and node.type=='GROUP' else None
        alias=src and any(profiles.guess(getattr(src,a,'')) for a in ('name_j','name_e'))
        if not context and initial!='GENERAL' and (profiles.guess(mat.name) or alias):
            return initial,'原材质标签'
        n=surface(mat,node)
        if not n:return context or (initial,'保留原图' if initial=='GENERAL' else '部件名')
        def scalar(labels):
            i=socket(n,labels,'VALUE')
            if i is None:return None
            if not i.is_linked:
                return float(i.default_value)
            src=link(i)
            if src and src.node.type=='VALUE':return float(src.default_value)
            data=packed(i)
            if data:
                image,uv,channel=data
                p=self.sample(ob,k,image,uv)
                if p is None:return None
                channel=0 if channel is None else channel
                return float(np.median(p[:,channel]))
        def score(labels):return scalar(labels)or 0.
        if score(TRANS)>.43:return 'GLASS','透射权重'
        emit=score(LIGHT)
        color=socket(n,{'emissioncolor','emission','发光颜色','光效颜色'},'RGBA')
        if emit>.04 and color and (color.is_linked or max(color.default_value[:3])>.005):
            return 'EMISSION','发光颜色和强度'
        if score(METAL)>.48:return 'METAL','金属度或打包贴图'
        if context:return context
        if kind=='PERSON':
            from . import anatomy
            mmd=n.type=='GROUP' and n.node_tree and n.node_tree.name.split('.')[0]=='MMDShaderDev'
            inferred=anatomy.infer(self,ob,k,n,'MMD' if mmd else 'PBR')
            if inferred:return inferred
            if mmd and initial in {'HAIR','EYE','FACE','SCLERA','SKIN','INK','MOUTH'} and not profiles.guess(ob.name):
                # A shared atlas called Face, Hair or Body is not positive anatomy.
                initial='GENERAL'
        if score(SHEEN)>.18:return 'CLOTH','绒光权重'
        if initial!='GENERAL':return initial,'节点、纹理或部件名'
        a=scalar(ALPHA)
        if a is not None and a<.87 and not socket(n,ALPHA,'VALUE').is_linked:
            return 'TRANSPARENT','低透明度'
        t=base(n);tex=image_path(t)
        label=profiles.guess(tex[0].name.rsplit('.',1)[0]) if tex else None
        h=self.units.get(ob)
        human=self.rigged.get(h,False)
        if not human and h and len(self.groups[h])>1 and h.type=='EMPTY' and profiles.guess(h.name)=='METAL':
            return 'METAL','机械部件组'
        if label and label not in {'SKIN','FACE','HAIR','EYE','INK','SCLERA'}:return label,'底色纹理'
        if n.type=='GROUP' and n.node_tree and n.node_tree.name.split('.')[0]!='MMDShaderDev':
            group=profiles.guess(n.node_tree.name)
            if group=='METAL' and score(METAL)>.25:return group,'着色组和金属度'
        name=mat.name.lower()
        tokens=profiles._tokenize(mat.name)
        if tokens & {'headphones','headphone','earpiece','headset','goggles','earphones','eyewear'}:return 'ACCESSORY','佩饰词义'
        if re.search(r'(?<![a-z])(plate|armor|armour|alloy|aluminum|aluminium|steel|brass)(?![a-z])|装甲|锻钢|合金|拉丝钢|铝合金',name):
            return 'METAL','表面工艺'
        if tokens & {'jacket','suit','cap','robe','socks','gloves','fabric','pants','hood','uniform','pouches','tunic','beanie','headband','clothing'} or re.search('外衣|手袋|内衬|内胆|披肩',name):
            return 'CLOTH','服饰词义'
        rough=scalar(ROUGH)
        if score(SKIN)>.07 and human:return 'SKIN','人形骨架及次表面'
        if not h:return 'GENERAL','证据不足'
        if human and len(self.groups[h])==1 and len(ob.material_slots)==1:
            return ('CLOTH','人形单图集与高粗糙度') if tex and rough is not None and rough>.72 else ('GENERAL','共用单张图集')
        if h and not human and len(self.groups[h])>4 and n.type=='GROUP' and group_base(n):
            return 'PROP','多部件着色组'
        if rough is not None and 0.<rough<.25 and score(METAL)<.15 and score(TRANS)<.08 and not human:
            return 'PLASTIC','非金属光滑表面'
        tri=self.geometry(ob).get(k)
        if tri is None:return 'GENERAL','证据不足'
        xyz,loops=tri
        lower,upper=self.bounds[h]
        size=upper-lower
        H=max(size[2],.00001)
        span=np.ptp(xyz,axis=0)/H
        centre=(xyz.mean(0)-lower)/H
        z=centre[2]
        colors=None
        if tex:
            sample=self.sample(ob,k,*tex)
            if sample is not None:
                c=sample[sample[:,3]>.28,:3]
                if len(c):
                    colors=np.median(c,axis=0)
                    if tex[0].is_float or tex[0].colorspace_settings.name in {'Non-Color','Linear Rec.709'}:colors=np.maximum(0,colors)**.45
        if colors is None and t is not None and not t.is_linked:colors=np.maximum(np.array(t.default_value[:3]),0.)**.45
        if colors is not None:
            r,g,b=colors
            warm=r>.52 and r>g+.022 and g>b-.04 and b>.22 and r-g<.37
            if human and warm:
                if .72<z<.99 and .046<span[0]<.24 and .05<span[2]<.23 and span[1]<.24:
                    return 'FACE','头部位置、范围与肤色'
                if z>.15 and span[2]>.08:return 'SKIN','人形区域和肤色'
            if human and .83<z<.99 and span[0]<.13 and span[2]<.041 and np.ptp(colors)>.14 and min(colors)<.55:
                return 'EYE','眼位范围和色彩'
            if not human and g>r*1.14 and g>b*1.23 and len(xyz)>45 and socket(n,ALPHA) and socket(n,ALPHA).is_linked:
                return 'FOLIAGE','绿色薄片和遮罩'
        if human:
            if z>.78 and .09<span[0]<.25 and span[2]>.1 and (a is not None and a<.99 or
                    len(xyz)>180 and tex and socket(n,ALPHA)and socket(n,ALPHA).is_linked):
                return 'HAIR','头部范围与发片遮罩'
            if .13<z<.78 and max(span)>.17 and rough is not None and rough>.62:
                return 'CLOTH','身体区域和粗糙度'
        return 'GENERAL','证据不足'


