# SPDX-License-Identifier: GPL-3.0-or-later
"""Move the artist's painted locks in a deformation-tracked coordinate frame.
Analysis never writes a pixel in the original texture. All products are
in-memory packed data images. Downstream animation needs no callback."""
from collections import defaultdict
import bpy,hashlib,json,math,tempfile
from pathlib import Path
import numpy as np
from . import headframe,lift,portrait,sdf2,tune,normals
from .shaders import put
VERSION='original-light/7b'
ATTR='di_lock_07'
PROOF='DI · 原纹检查'

def base_tex(mat):
    from . import convert
    if not mat or not mat.node_tree:return
    node,_,_=convert.inspect(mat)
    if not node:return
    sock=node.inputs.get('Base Tex' if node.type=='GROUP' else 'Base Color')
    if not sock or not sock.is_linked:return
    link=sock.links[0];n=link.from_node
    if n.type!='TEX_IMAGE' or n.mute or link.from_socket.name!='Color' or n.projection!='FLAT':return
    image=n.image
    if not image or image.source not in {'FILE','GENERATED'} or image.type not in {'IMAGE','UV_TEST'}:return
    inp=n.inputs['Vector'];uv=''
    if inp.is_linked:
        frm=inp.links[0].from_node;out=inp.links[0].from_socket
        if frm.type=='UVMAP':uv=frm.uv_map
        elif frm.type=='TEX_COORD' and out.name=='UV':pass
        elif frm.type=='GROUP' and frm.name.startswith('mmd_tex_uv') and out.name=='Base UV':pass
        else:return
    return image,uv

def geom(ob,face,slots,layer,s):
    me=ob.data
    direction=headframe.FRONTS[s.sdf_front]
    f=np.array(direction,np.float32)
    basis=np.array([(-f[1],f[0],0.),direction,(0.,0.,1.)],np.float32)
    points=np.empty((len(me.vertices),3),np.float32)
    me.vertices.foreach_get('co',points.ravel())
    if isinstance(face,dict):
        points-=np.array(face['origin'],np.float32)
        basis=np.asarray(face['basis'],np.float32)
    points=points@basis.T
    tri=np.array([(t.vertices[:],t.loops[:])for t in me.loop_triangles if t.material_index in slots],np.int32)
    if not len(tri):return
    if isinstance(face,dict):
        lo=np.array(face['low'],np.float32)[[0,2,1]]
        d=np.array(face['span'],np.float32)[[0,2,1]]
        hi=lo+d
    else:
        fv=[p.vertices[:]for p in me.polygons if p.material_index==face]
        if not fv:return
        if all(len(v)==3 for v in fv):centers=points[np.asarray(fv)].mean(1)
        else:centers=np.array([points[list(v)].mean(0)for v in fv])
        lo=centers.min(0);hi=centers.max(0);d=hi-lo
    if min(d[0],d[2])<=.00001:return
    points-=np.array([lo[0]+d[0]*.5,hi[1]-.52*d[0],lo[2]],np.float32)
    points/=np.array([d[0],d[0],d[2]],np.float32)
    uv=np.empty((len(me.loops),2),np.float32)
    layer.uv.foreach_get('vector',uv.ravel())
    uvt=uv[tri[:,1]];obj=points[tri[:,0]]
    if not np.isfinite(uvt).all() or not np.isfinite(obj).all():return
    if uvt.min()<-.01 or uvt.max()>1.01:return
    return uvt,obj

def load_pixels(img):
    w,h=img.size
    if min(w,h)<24 or max(w,h)>4096 or w*h>16777216:raise ValueError('请用单张不超过 4096² 像素的发色贴图')
    if len(img.pixels)!=w*h*4:raise ValueError('需要可采样的 RGB 发色图')
    buf=sdf2.pixels(img)
    if not np.isfinite(buf).all():raise ValueError('发色图含有非有限值')
    if img.alpha_mode=='NONE':buf[:,:,3]=1.
    if max(w,h)>2048:
        # Two-by-two box unless the long edge is an odd number.
        if w%2==0 and h%2==0:
            buf=(buf[::2,::2]+buf[::2,1::2]+buf[1::2,::2]+buf[1::2,1::2])*.25
        else:buf=buf[::2,::2].copy()
    return buf

def packed(key,which,buf,meta):
    with tempfile.TemporaryDirectory(prefix='dawn-ink-hair-') as td:
        path=Path(td)/('di-'+which+'-'+key[:9]+'.png')
        path.write_bytes(sdf2.encode_png(buf))
        image=bpy.data.images.load(str(path),check_existing=False)
        try:
            image.name='DI · '+('原画亮纹差值' if which=='uv' else '原画弧面高光')+' / '+key[:7]
            image.colorspace_settings.name='Non-Color'
            image.pack()
            if not image.packed_file or tuple(image.size)!=(buf.shape[1],buf.shape[0]):raise ValueError('发丝图像未能打包')
            image['_di_lock_id']=key+which
            image['_di_lock_meta']=json.dumps(meta)
        except Exception:
            bpy.data.images.remove(image)
            raise
    return image

def collect(ob,face,slots,img,layer,s):
    raw=geom(ob,face,slots,layer,s)
    if not raw:return None,'没有同网格的标准发片 UV'
    uv,coords=raw
    pix=load_pixels(img)
    srgb=not img.is_float and img.colorspace_settings.name in {'sRGB','sRGB - Texture','Utility - sRGB - Texture'}
    if not srgb and not img.is_float and img.colorspace_settings.name not in {'Non-Color','Linear Rec.709','Linear'}:
        return None,'发色图色彩空间不受支持'
    custom=None
    mode=s.trace_mode
    source_id=hashlib.sha256(np.ascontiguousarray(pix)).hexdigest()[:24]
    if mode in {'MASK','CUT'}:
        if not s.trace_guide:return None,'请指定黑白引导图'
        if s.trace_guide.get('_di_guide_for','') not in {'',source_id}:
            mode='AUTO'
        else:
            rgb=load_pixels(s.trace_guide);custom=lift.luma(rgb[:,:,:3])*rgb[:,:,3]
    sig=hashlib.sha256((VERSION+str((round(s.trace_bias,4),mode,srgb,pix.shape,layer.name))).encode())
    for mem in (pix,uv,coords):sig.update(np.ascontiguousarray(mem))
    if custom is not None:
        sig.update(str(custom.shape).encode())
        sig.update(np.ascontiguousarray(custom))
    key=sig.hexdigest()[:24]
    found={im.get('_di_lock_id'):im for im in bpy.data.images if im.get('_di_lock_id') and im.packed_file and not im.is_dirty and not im.library and im.colorspace_settings.name=='Non-Color'}
    eraser=found.get(key+'uv');band=found.get(key+'crown')
    if eraser and band:
        meta=json.loads(band['_di_lock_meta'])
    else:
        samples=lift.sample(uv,coords,*pix.shape[:2])
        data=lift.separate(pix,samples,custom if mode=='MASK' else None,s.trace_bias,srgb,custom if mode=='CUT' else None)
        if not data:return None,'没有可靠的亮纹，保留原色'
        erase,atlas,meta=data
        eraser=packed(key,'uv',erase,meta)
        band=packed(key,'crown',atlas,meta)
    return (key,eraser,band,layer.name,dict(meta,source_id=source_id)),'已提取'

def prepare(plan,s):
    data={};status={}
    if not s.hair_v2 or s.trace_mode=='OFF':return data,status
    groups=defaultdict(list)
    for it in plan:
        if it.role!='HAIR' or it.sample:continue
        k=(it.obj,it.idx)
        if not it.src:continue
        source=base_tex(it.src)
        if not source:
            status[k]='请用 MMD 底图或直接连接的基础色 UV'
            continue
        image,uv=source
        groups[(it.obj,image,uv)].append(it.idx)
    for (ob,img,uv),slots in groups.items():
        mod=normals.modifier(ob);g=mod.node_group if mod else None
        layer=ob.data.uv_layers.get(uv) if uv else next((l for l in ob.data.uv_layers if l.active_render),None)
        face=g.get('_di_head_slot',-1) if g else -1
        blob=None
        if face<0 and g:
            from . import crown
            face=crown.previous(ob,g,s)
        if face is None or (isinstance(face,int) and face<0):message='请选主脸和同一骨架的头发一起套用'
        elif not layer:message='找不到发片 UV'
        elif isinstance(face,dict) and not any(i in face['slots'] for i in slots):message='不在选中角色的头部范围'
        else:
            try:blob,message=collect(ob,face,slots,img,layer,s)
            except (ValueError,RuntimeError,MemoryError,OSError,IndexError,KeyError,TypeError) as e:
                message='已保留原色 · '+(str(e)[:50] or '图像资源不足')
        for idx in slots:
            if blob:data[(ob,idx)]=blob
            status[(ob,idx)]=message
    return data,status

def shader(g,s,base,release):
    key,erase,atlas,layer,meta=release
    g['_di_lock_tag']=key;g['_di_lock_pixels']=meta['n']
    g['_di_lock_level']=meta['level']
    g['_di_source_id']=meta['source_id']
    p=portrait.Graph(g,-3520,-5390)
    m,v=p.math,p.vec
    add=lambda a,b:m('ADD',a,b)
    mul=lambda a,b:m('MULTIPLY',a,b)
    sub=lambda a,b:m('SUBTRACT',a,b)
    def tex(im,uv,label):
        n=p.node('ShaderNodeTexImage',label);n.image=im;n.interpolation='Linear'
        n.extension='REPEAT' if im==atlas else 'EXTEND'
        put(g,n.inputs[0],uv)
        return n.outputs[0]
    uv=p.node('ShaderNodeUVMap','保留底色 UV');uv.uv_map=layer
    src=tex(erase,uv.outputs[0],'从原贴图提取的逐色差值')
    axis=p.attr(ATTR)
    x,y,h=p.split(axis)
    bearing=m('ARCTAN2',x,y)
    side,front,alt=p.split(p.attr(headframe.LIGHT))
    u=add(.5,mul(bearing,1./(math.pi*2.)))
    param=lambda key:tune.val(g,s,key)
    travel=mul(param('trace_span'),param('hair_follow'))
    swap=mul(m('GREATER_THAN',v('DOT_PRODUCT',axis,axis),.00000001),param('trace_mix'))
    a=sub(u,mul(.066,mul(side,travel)))
    rise=add(mul(.124,sub(alt,.49)),mul(.031,mul(side,m('SINE',bearing))))
    b=m('DIVIDE',sub(sub(h,lift.FLOOR),mul(rise,travel)),lift.SPAN)
    b=m('MINIMUM',.998,m('MAXIMUM',b,.002))
    moved=tex(atlas,p.combine(a,b),'原笔触 · 头部弧面重投影')
    lum=lambda c:v('DOT_PRODUCT',c,(.2126,.7152,.0722))
    baked=lum(src)
    dyn=lum(moved)
    selected=add(mul(m('SINE',bearing),side),mul(m('COSINE',bearing),front))
    fade=p.ramp(selected,-.55,.68,'背光侧淡出')
    face=mul(add(.24,mul(.76,fade)),p.ramp(front,-.96,-.15))
    # The source residual contains the colour needed to restore albedo.
    # Reapply its value through a tinted lobe rather than inverting dye colour.
    scale=max(.02,float(meta['level']))
    peak=max(.115,min(.218,scale*1.45))
    recovered=v('MAXIMUM',(0.,0.,0.),v('SUBTRACT',base,v('SCALE',src,swap)),'移除固定亮纹')
    signal=mul(mul(dyn,peak/scale),mul(mul(param('trace_gain'),swap),face))
    q=p.node('ShaderNodeValue','原纹检查 · 成片 / 提取 / 移动 / 底色')
    q.name=PROOF;q.outputs[0].default_value=0.
    return (recovered,signal,swap,q.outputs[0],mul(baked,1./scale),mul(mul(dyn,1./scale),face))

def finish(g,s,trace,col):
    base,_,_,mode,a,b=trace
    p=portrait.Graph(g,-1210,-7410)
    def mix(f,x,y):
        n=p.node('ShaderNodeMixRGB','独立检查')
        for sock,value in zip(n.inputs,(f,x,y)):put(g,sock,value)
        return n.outputs[0]
    view=p.mix(a,b,p.math('GREATER_THAN',mode,1.5))
    mask=mix(view,(.008,.018,.034,1.),(.99,.802,.466,1.))
    return mix(p.math('GREATER_THAN',mode,.5),col,mix(p.math('GREATER_THAN',mode,2.5),mask,base))

def channels(ob):
    seen=set()
    if not ob or ob.type!='MESH':return
    for slot in ob.material_slots:
        m=slot.material
        if not m or not m.node_tree:continue
        root=m.node_tree.nodes.get('Dawn Ink')
        tree=getattr(root,'node_tree',None)
        if tree and tree.is_editable and tree not in seen and tree.get('_di_lock_tag') and tree.nodes.get(PROOF):
            seen.add(tree)
            yield tree
class DAWNINK_OT_trace(bpy.types.Operator):
    """只在当前角色上检查原画亮纹。选成片恢复正常显示后再渲染"""
    bl_label='原画高光分层检查'
    bl_idname='dawn_ink.trace_check'
    bl_options={'REGISTER','UNDO'}
    check:bpy.props.IntProperty(min=0,max=3)
    def execute(self,context):
        ob=context.active_object
        if not ob or not ob.select_get():return {'CANCELLED'}
        trees=list(channels(ob))
        if not trees:return {'CANCELLED'}
        for tree in trees:tree.nodes[PROOF].outputs[0].default_value=float(self.check)
        return {'FINISHED'}

def draw(col,ob,live,s):
    from .desk import row_live
    col.row(align=True).prop(s,'trace_mode',expand=True)
    if s.trace_mode in {'AUTO','CUT'}:col.prop(s,'trace_bias',slider=True)
    if s.trace_mode in {'MASK','CUT'}:
        col.template_ID(s,'trace_guide',open='image.open')
        col.label(text='黑色保护 · 白色'+('沿用自动提取' if s.trace_mode=='CUT' else '手动指定亮纹'))
        col.operator('dawn_ink.read_guide',text='导入灰度 PNG',icon='IMPORT')
    trees=list(channels(ob))
    if trees:
        col.label(text='已分离 %d 组发色图 · %s 像素'%(len(trees),format(sum(g['_di_lock_pixels']for g in trees),',')),icon='CHECKMARK')
        row=col.row(align=True)
        proof=int(trees[0].nodes[PROOF].outputs[0].default_value)
        for i,title in enumerate(('成片','提取','移动','底色')):
            row.operator('dawn_ink.trace_check',text=title,depress=i==proof).check=i
        if proof:col.label(text='检查视图会渲染，请切回成片',icon='ERROR')
        row=col.row(align=True)
        row.operator('dawn_ink.make_guide',text='生成微调图',icon='IMAGE_DATA')
        row.operator('dawn_ink.export_guide',text='导出 PNG',icon='EXPORT')
        for k in ('trace_mix','trace_span','trace_gain'):row_live(col,live,k,s)
    elif ob and ob.type=='MESH' and s.trace_mode!='OFF':
        status=next((slot.material.get('_di_lock_status')for slot in ob.material_slots if slot.material and slot.material.get('_di_lock_status')),None)
        col.label(text=status or '套用画风时分析发色图',icon='INFO')
    col.label(text='模式、筛选和遮罩在更新材质后生效')
