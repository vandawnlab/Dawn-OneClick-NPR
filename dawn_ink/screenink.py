# SPDX-License-Identifier: GPL-3.0-or-later
"""Pixel outlines for the active view layer, placed after the artist's grade."""
import bpy

TAG='_di_screen_v3'
KEY='DawnInk.Screen.3'
class Conflict(Exception):
    pass

def _effect(tree):
    if tree:
        return next((n for n in tree.nodes if n.get(TAG)==KEY),None)

def _insert(tree,kind,x,y,label):
    node=tree.nodes.new(kind)
    node.location=(x,y)
    node.label=label
    return node

def build(s):
    g=bpy.data.node_groups.new('Dawn Ink · 屏幕线','CompositorNodeTree')
    try:
        g[TAG]=KEY
        for socket,kind,side in [('图像','Color','INPUT'),('深度','Float','INPUT'),('图像','Color','OUTPUT')]:
            g.interface.new_socket(name=socket,in_out=side,socket_type='NodeSocket'+kind)
        def node(kind,x,y,title=''):
            return _insert(g,kind,x,y,title)
        def put(socket,value):
            if isinstance(value,bpy.types.NodeSocket):
                g.links.new(value,socket)
            else:
                socket.default_value=value
        def scalar(op,x,y,a,b,title=''):
            n=node('ShaderNodeMath',x,y,title)
            n.operation=op
            put(n.inputs[0],a)
            put(n.inputs[1],b)
            return n.outputs[0]
        def morph(x,y,mask,px,title):
            if not px:
                return mask
            n=node('CompositorNodeDilateErode',x,y,title)
            put(n.inputs[0],mask)
            n.inputs['Type'].default_value='Distance'
            n.inputs['Size'].default_value=px
            return n.outputs[0]
        width=int(s.screen_width)
        src=node('NodeGroupInput',-2130,370)
        img,z=src.outputs[:2]
        # A bounded, inverse-depth signal avoids half-float overflow in comp.
        # Detect discontinuities over ONE pixel regardless of final line width.
        depth=scalar('DIVIDE',-1710,500,1.,scalar('ADD',-1920,500,z,1.),'反深度')
        far=morph(-1495,610,depth,-1,'远侧')
        near=morph(-1495,260,depth,1,'近侧')
        # Odd widths start with the foreground pixel, even widths straddle the edge.
        # Cancel constant slopes on grazing faces; only abrupt changes leave a mark.
        inner=scalar('SUBTRACT',-1270,650,depth,far)
        outer=scalar('SUBTRACT',-1270,340,near,depth)
        change=scalar('SUBTRACT',-1040,535,inner,outer,'忽略斜面')
        original_change=change
        if width%2==0:
            change=scalar('ABSOLUTE',-835,535,change,0.)
        fraction=scalar('DIVIDE',-620,540,change,near,'相邻像素的相对深度')
        cutoff=node('ShaderNodeMapRange',-395,535,'抑制小起伏与闪烁')
        cutoff.interpolation_type='SMOOTHSTEP'
        cutoff.clamp=True
        put(cutoff.inputs[0],fraction)
        cutoff.inputs[1].default_value=.7*s.screen_threshold
        cutoff.inputs[2].default_value=1.3*s.screen_threshold
        seed=cutoff.outputs[0]
        if s.line_support:
            from .continuity import connected
            seed=connected(g,seed,fraction)
            g['_di_line_support']=True
        stroke=morph(-160,530,seed,(width-1)//2,'屏幕像素扩展')
        split=node('CompositorNodeSeparateColor',-1040,-150,'保留透明度')
        put(split.inputs[0],img)
        alpha=split.outputs['Alpha']
        thin=morph(-795,-145,alpha,-width,'透明部分向内描线')
        border=scalar('SUBTRACT',-560,-130,alpha,thin)
        combined=scalar('MAXIMUM',55,390,stroke,border,'深度与透明轮廓')
        if s.screen_adapt and s.medium!='PIXEL':
            # Measure foreground depth for both sides of a silhouette. Using Z
            # directly on the outside would sample infinity and shear the line.
            extent=max(1,(width+1)//2)
            foreground=morph(-1440,1270,depth,extent,'邻近可见表面')
            blend=node('ShaderNodeMapRange',-1180,1230,'距离自适应')
            blend.interpolation_type='SMOOTHSTEP'
            blend.clamp=True
            put(blend.inputs[0],foreground)
            blend.inputs[1].default_value=1./(1.+max(s.ink_near+.01,s.ink_far))
            blend.inputs[2].default_value=1./(1.+s.ink_near)
            if width%2==0:
                ratio=scalar('DIVIDE',-790,1080,original_change,near,'前景单像素')
                one=node('ShaderNodeMapRange',-540,1090,'远景单像素')
                one.interpolation_type='SMOOTHSTEP'
                one.clamp=True
                put(one.inputs[0],ratio)
                one.inputs[1].default_value=.7*s.screen_threshold
                one.inputs[2].default_value=1.3*s.screen_threshold
                edge=one.outputs[0]
                if s.line_support:
                    edge=connected(g,edge,ratio,top=2620)
            else:edge=seed
            narrow=scalar('SUBTRACT',-560,1490,alpha,morph(-795,1460,alpha,-1,'远景透明边'))
            line=scalar('MAXIMUM',-325,1200,narrow,edge)
            faded=scalar('MULTIPLY',-95,1220,line,s.ink_fade,'远景浓度')
            remain=scalar('SUBTRACT',165,1190,combined,faded)
            delta=scalar('MULTIPLY',375,1120,remain,blend.outputs[0])
            combined=scalar('ADD',595,1100,faded,delta,'远近线宽过渡')
            g['_di_adaptive']=True
        aa=node('CompositorNodeAntiAliasing',280,390,'轮廓抗锯齿')
        put(aa.inputs[0],combined)
        fac=scalar('MULTIPLY',515,390,aa.outputs[0],s.screen_opacity,'线条浓度')
        ink=node('CompositorNodeSetAlpha',495,110,'预乘线色')
        ink.inputs[0].default_value=(*s.ink_color,1.)
        ink.inputs['Type'].default_value='Apply Mask'
        put(ink.inputs[1],alpha)
        paint=node('ShaderNodeMix',740,385,'混合描线')
        paint.data_type='RGBA'
        put(paint.inputs[0],fac)
        put(paint.inputs[6],img)
        put(paint.inputs[7],ink.outputs[0])
        hold=node('CompositorNodeSetAlpha',970,380,'恢复原透明度')
        hold.inputs['Type'].default_value='Replace Alpha'
        put(hold.inputs[0],paint.outputs[2])
        put(hold.inputs[1],alpha)
        result=hold.outputs[0] if s.screen_opacity>0 else img
        right=1200
        if getattr(s,'pixel_mode',False):
            # The main image sample uses averaged coordinates. Sampling
            # the block centres with nearest interpolation prevents edge blurring.
            size=max(1,int(getattr(s,'pixel_size',5)))
            steps=int(getattr(s,'pixel_levels',5))-1
            sprite_mode=getattr(s,'pixel_grid','BLOCK')=='SPRITE'
            if size>1 or sprite_mode:
                if sprite_mode:
                    from . import sprite
                    size=sprite.dynamic(s,g,node,put,scalar,img,right)
                unscaled=result
                coords=node('CompositorNodeImageCoordinates',right,145,'整图坐标')
                put(coords.inputs[0],result)
                tiles=node('CompositorNodePixelate',right+210,145,'块中心坐标')
                put(tiles.inputs['Size'],size)
                put(tiles.inputs[0],coords.outputs['Normalized'])
                uv=node('ShaderNodeVectorMath',right+420,145,'UV 有效区域')
                uv.operation='ADD'
                uv.inputs[1].default_value=(0.,0.,1.)
                put(uv.inputs[0],tiles.outputs[0])
                sample=node('CompositorNodeMapUV',right+630,380,'最近邻色块')
                sample.inputs['Interpolation'].default_value='Nearest'
                sample.inputs['Extension X'].default_value='Extend'
                sample.inputs['Extension Y'].default_value='Extend'
                put(sample.inputs[0],result)
                put(sample.inputs[1],uv.outputs[0])
                result=sample.outputs[0]
                right+=840
                if getattr(s,'pixel_lines',0.)>0. and steps>0:
                    # An opaque block whose centroid missed a thin dark stroke
                    # can lose an entire mouth. Recover its local coverage
                    # before quantization. Leave alpha and cut-outs untouched.
                    avg=node('CompositorNodePixelate',right-180,-280,'暗线覆盖采样')
                    put(avg.inputs['Size'],size)
                    put(avg.inputs[0],unscaled)
                    def luma(whole,y):
                        f=node('ShaderNodeVectorMath',right,y,'色块亮度')
                        f.operation='DOT_PRODUCT'
                        put(f.inputs[0],whole)
                        f.inputs[1].default_value=(.2126,.7152,.0722)
                        return f.outputs[1]
                    def solid(whole,y):
                        sep=node('CompositorNodeSeparateColor',right,y,'跳过透明边缘')
                        put(sep.inputs[0],whole)
                        return scalar('GREATER_THAN',right+230,y,sep.outputs[3],.999)
                    diff=scalar('SUBTRACT',right+210,160,luma(result,355),luma(avg.outputs[0],95))
                    opaque=scalar('MULTIPLY',right+450,-500,solid(result,-240),solid(avg.outputs[0],-560))
                    line=node('ShaderNodeMapRange',right+450,245,'补回遗漏细线')
                    line.interpolation_type='SMOOTHSTEP'
                    line.clamp=True
                    for j,v in enumerate((diff,.008,.052,0.,s.pixel_lines)):put(line.inputs[j],v)
                    weight=scalar('MULTIPLY',right+690,0,line.outputs[0],opaque)
                    mix=node('ShaderNodeMix',right+900,380,'像素内暗线保护')
                    mix.data_type='RGBA'
                    put(mix.inputs[0],weight)
                    put(mix.inputs[6],result)
                    put(mix.inputs[7],avg.outputs[0])
                    keep=node('CompositorNodeSeparateColor',right+700,-300,'中心像素透明度')
                    put(keep.inputs[0],result)
                    restore=node('CompositorNodeSetAlpha',right+1120,380,'锁定中心像素透明度')
                    restore.inputs['Type'].default_value='Replace Alpha'
                    put(restore.inputs[0],mix.outputs[2])
                    put(restore.inputs[1],keep.outputs[3])
                    result=restore.outputs[0]
                    right+=1350
            if steps>0:
                # Quantize straight, display-like RGB. Reapply the sampled alpha
                # exactly, including on transparent plates and masked cut-outs.
                alpha=node('CompositorNodeSeparateColor',right,100,'保留像素透明度')
                put(alpha.inputs[0],result)
                straight=node('CompositorNodePremulKey',right,380,'分离透明度')
                straight.inputs['Type'].default_value='To Straight'
                put(straight.inputs[0],result)
                enc=node('ShaderNodeGamma',right+210,380,'感知亮度')
                enc.inputs[1].default_value=1./2.2
                put(enc.inputs[0],straight.outputs[0])
                rgb=enc.outputs[0]
                right+=420
                for fn,v,title in [('MAXIMUM',0.,'裁负值'),('MINIMUM',1.,'限制高光')]:
                    a=node('ShaderNodeVectorMath',right,380,title)
                    a.operation=fn
                    put(a.inputs[0],rgb)
                    a.inputs[1].default_value=(v,v,v)
                    rgb=a.outputs[0]
                    right+=210
                if getattr(s,'pixel_palette','RGB')=='HSV':
                    # Independent RGB steps can tint a blue sky green or pink.
                    # Quantize hue on the circle, saturation and value instead.
                    sep=node('CompositorNodeSeparateColor',right,380,'分离色相、饱和度与明度')
                    sep.mode='HSV'
                    put(sep.inputs[0],rgb)
                    join=node('CompositorNodeCombineColor',right+840,380,'重组像素色板')
                    join.mode='HSV'
                    counts=(max(24,6*steps),2*steps,steps)
                    for k,(nsteps,caption) in enumerate(zip(counts,('色相','饱和度','明度'))):
                        row=420-235*k
                        up=scalar('MULTIPLY',right+210,row,sep.outputs[k],nsteps,caption+'分级')
                        rounded=scalar('ROUND',right+420,row,up,0.,'四舍五入')
                        dn=scalar('DIVIDE',right+630,row,rounded,nsteps,caption+'还原')
                        put(join.inputs[k],dn)
                    rgb=join.outputs[0]
                    right+=1050
                else:
                    for fn,v,title in [('MULTIPLY',steps,'映射色阶'),('ROUND',None,'四舍五入'),
                                       ('DIVIDE',steps,'还原色阶')]:
                        a=node('ShaderNodeVectorMath',right,380,title)
                        a.operation=fn
                        put(a.inputs[0],rgb)
                        if v is not None:
                            a.inputs[1].default_value=(v,v,v)
                        rgb=a.outputs[0]
                        right+=210
                dec=node('ShaderNodeGamma',right,380,'回到线性颜色')
                dec.inputs[1].default_value=2.2
                put(dec.inputs[0],rgb)
                premul=node('CompositorNodeSetAlpha',right+210,380,'合并透明度')
                premul.inputs['Type'].default_value='Apply Mask'
                put(premul.inputs[0],dec.outputs[0])
                put(premul.inputs[1],alpha.outputs['Alpha'])
                result=premul.outputs[0]
                right+=420
        end=node('NodeGroupOutput',right,380)
        put(end.inputs[0],result)
        return g
    except Exception:
        bpy.data.node_groups.remove(g)
        raise

def _editable(tree):
    if tree and (tree.library or tree.override_library or not tree.is_editable or
                 tree.users-int(tree.use_fake_user)>1):
        raise Conflict('合成节点树共享或只读，请先制作单用户副本')

def _final(tree):
    ends=[n for n in tree.nodes if n.type=='GROUP_OUTPUT' and n.is_active_output]
    if len(ends)!=1 or not ends[0].inputs or ends[0].inputs[0].type!='RGBA':
        raise Conflict('请先把合成图像连接到活动组输出的首个颜色输入')
    socket=ends[0].inputs[0]
    if not socket.is_linked:
        raise Conflict('现有合成尚未连接，已保留')
    return socket

def _source(tree,scene,layer):
    end=_final(tree)
    stack=[end.links[0].from_node]
    used=set()
    sources=[]
    # Refuse spatial remapping, foreign plates or hidden sources in subgroups.
    unsafe={'CROP','TRANSFORM','MAP_UV','SCALE','TRANSLATE','ROTATE','FLIP','DISPLACE',
            'MOVIEDISTORTION','LENSDIST','CORNERPIN','PLANETRACKDEFORM','GROUP','IMAGE',
            'MOVIECLIP','SEQUENCER_STRIP_INFO'}
    while stack:
        n=stack.pop()
        if n in used:
            continue
        used.add(n)
        if n.type=='R_LAYERS':
            sources.append(n)
        elif n.type in unsafe and not n.mute:
            raise Conflict('现有合成含变换、素材或嵌套组，无法保证深度对齐，已保留')
        else:
            stack.extend(k.from_node for i in n.inputs for k in i.links)
    if len(sources)!=1 or sources[0].scene!=scene or sources[0].layer!=layer.name:
        raise Conflict('合成需来自当前视图层的单个渲染层，现有合成已保留')
    return sources[0],end

def _connected(tree,fx):
    if not fx.node_tree or fx.node_tree.get(TAG)!=KEY or len(fx.inputs)<2 or not all(i.is_linked for i in fx.inputs[:2]):
        raise Conflict('描边节点已手动更改，已保护当前合成')
    end=_final(tree)
    if end.links[0].from_node!=fx or len(fx.outputs[0].links)!=1:
        raise Conflict('描边输出已手动改接，已保护当前合成')
    source=fx.inputs[1].links[0]
    if source.from_node.type!='R_LAYERS' or source.from_socket!=source.from_node.outputs.get('Depth'):
        raise Conflict('描边深度源已更改，已保护当前合成')
    return fx.inputs[0].links[0].from_socket,source.from_node,end

def _dither(sc,fx,active):
    # Dither is applied AFTER compositing. Even a one-code-value perturbation
    # breaks uniform pixel blocks. Retain the user's setting for restoration.
    key='_di_dither'
    current=sc.render.dither_intensity
    if active:
        if key not in fx or current!=0:
            fx[key]=float(current)
        sc.render.dither_intensity=0.
    elif key in fx:
        if current==0:
            sc.render.dither_intensity=fx[key]
        del fx[key]

def _update(context):
    sc=context.scene
    layer=context.view_layer
    tree=sc.compositing_node_group
    _editable(tree)
    fx=_effect(tree)
    if sc.render.engine not in {'CYCLES','BLENDER_EEVEE'}:
        raise Conflict('屏幕描边需要 Cycles 或 EEVEE')
    if not layer.use:
        raise Conflict('请启用当前渲染层')
    if tree and not sc.render.use_compositing:
        raise Conflict('现有合成已禁用，请先检查并手动启用合成')
    if fx:
        _,source,_=_connected(tree,fx)
        if source.layer!=layer.name or source.scene!=sc:
            raise Conflict('请切回原描边视图层')
        if not layer.use_pass_z:
            raise Conflict('深度通道已手动关闭，请先重新启用')
        new=build(sc.dawn_ink)
        old=fx.node_tree
        try:
            fx.node_tree=new
            _connected(tree,fx)
            _dither(sc,fx,getattr(sc.dawn_ink,'pixel_mode',False))
        except Exception:
            fx.node_tree=old
            if not new.users:
                bpy.data.node_groups.remove(new)
            raise
        return
    first=tree is None
    if not first:
        source,end=_source(tree,sc,layer)
    original_z=layer.use_pass_z
    original_comp=sc.render.use_compositing
    group=build(sc.dawn_ink)
    previous=None
    try:
        layer.use_pass_z=True
        sc.render.use_compositing=True
        if first:
            tree=bpy.data.node_groups.new('Dawn Ink · 合成','CompositorNodeTree')
            tree[TAG]=KEY
            tree.interface.new_socket(name='Image',in_out='OUTPUT',socket_type='NodeSocketColor')
            sc.compositing_node_group=tree
            source=_insert(tree,'CompositorNodeRLayers',-460,300,'渲染图像')
            source.scene=sc
            source.layer=layer.name
            output=_insert(tree,'NodeGroupOutput',245,300,'')
            end=output.inputs[0]
            previous=source.outputs['Image']
        else:
            previous=end.links[0].from_socket
        if not source.outputs.get('Depth'):
            raise Conflict('渲染层没有可用深度通道')
        x,y=end.node.location_absolute
        fx=_insert(tree,'CompositorNodeGroup',x-295,y if first else y-345,'Dawn Ink · 屏幕描边')
        fx.node_tree=group
        fx.width=225
        fx[TAG]=KEY
        fx['_di_z']=original_z
        fx['_di_enabled']=original_comp
        fx['_di_empty']=first
        tree.links.new(previous,fx.inputs[0])
        tree.links.new(source.outputs['Depth'],fx.inputs[1])
        tree.links.new(fx.outputs[0],end)
        _connected(tree,fx)
        _dither(sc,fx,getattr(sc.dawn_ink,'pixel_mode',False))
    except Exception:
        if first and tree:
            sc.compositing_node_group=None
            bpy.data.node_groups.remove(tree)
        elif not first and fx:
            tree.nodes.remove(fx)
            if previous and not end.is_linked:
                tree.links.new(previous,end)
        if not group.users:
            bpy.data.node_groups.remove(group)
        layer.use_pass_z=original_z
        sc.render.use_compositing=original_comp
        raise

def _remove(context):
    sc=context.scene
    t=sc.compositing_node_group
    _editable(t)
    fx=_effect(t)
    if not fx:
        raise Conflict('当前合成里没有 Dawn Ink 屏幕描边')
    prior,source,end=_connected(t,fx)
    layer=sc.view_layers.get(source.layer)
    if not layer or source.scene!=sc:
        raise Conflict('原始视图层已更改，已保留当前合成')
    reset_z=not fx.get('_di_z',True)
    enabled=bool(fx.get('_di_enabled',True))
    discard=(fx.get('_di_empty') and t.get(TAG)==KEY and len(t.nodes)==3 and
             prior==source.outputs.get('Image') and len(t.links)==3)
    _dither(sc,fx,False)
    if discard:
        sc.compositing_node_group=None
        sc.render.use_compositing=enabled
    else:
        t.links.new(prior,end)
        t.nodes.remove(fx)
    if reset_z and not any(n.type=='R_LAYERS' and n.scene==sc and n.layer==layer.name and
            n.outputs.get('Depth') and n.outputs['Depth'].is_linked
            for n in (() if discard else t.nodes)):
        layer.use_pass_z=False

class DAWNINK_OT_screen_apply(bpy.types.Operator):
    """将屏幕描边和可选像素化串入当前合成图像末端。F12 整幅渲染生效，单独移除"""
    bl_idname='dawn_ink.screen_apply'
    bl_label='应用 / 更新屏幕效果'
    bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        try:
            _update(context)
        except Conflict as ex:
            self.report({'WARNING'},str(ex))
            return {'CANCELLED'}
        self.report({'INFO'},'屏幕效果已启用，按 F12 查看')
        return {'FINISHED'}

class DAWNINK_OT_screen_remove(bpy.types.Operator):
    """移除屏幕描边和像素化，保留原图像链并还原未被其他节点使用的深度通道"""
    bl_idname='dawn_ink.screen_remove'
    bl_label='移除屏幕效果'
    bl_options={'REGISTER','UNDO'}
    @classmethod
    def poll(cls,context):
        return bool(_effect(context.scene.compositing_node_group))
    def execute(self,context):
        try:
            _remove(context)
        except Conflict as ex:
            self.report({'WARNING'},str(ex))
            return {'CANCELLED'}
        self.report({'INFO'},'已移除屏幕效果')
        return {'FINISHED'}

def draw(layout,context):
    box=layout.box()
    s=context.scene.dawn_ink
    fx=_effect(context.scene.compositing_node_group)
    box.label(text='描边与像素化 · F12 全图',icon='RENDER_STILL')
    box.prop(s,'screen_width',slider=True)
    box.prop(s,'screen_threshold',slider=True)
    box.prop(s,'screen_opacity',slider=True)
    box.prop(s,'line_support')
    if s.medium!='PIXEL':
        box.prop(s,'screen_adapt')
        if s.screen_adapt:
            box.prop(s,'ink_near')
            box.prop(s,'ink_far')
            box.prop(s,'ink_fade',slider=True)
            if s.ink_far<=s.ink_near:box.label(text='远景距离需要大于近景',icon='ERROR')
    box.prop(s,'ink_color',text='共用线色')
    if hasattr(s,'pixel_mode'):
        box.prop(s,'pixel_mode')
        if s.pixel_mode:
            from . import sprite
            sprite.draw(box,s)
            box.prop(s,'pixel_palette')
            if s.pixel_levels>1 and (s.pixel_size>1 or s.pixel_grid=='SPRITE'):box.prop(s,'pixel_lines',slider=True)
            box.prop(s,'pixel_levels',text='明度色阶' if s.pixel_palette=='HSV' else '每通道色阶',slider=True)
            box.label(text='线条浓度为 0 时只做像素化')
            box.label(text='像素化期间暂关输出抖动')
    box.operator('dawn_ink.screen_apply')
    if fx:
        box.operator('dawn_ink.screen_remove')

classes=(DAWNINK_OT_screen_apply,DAWNINK_OT_screen_remove)
