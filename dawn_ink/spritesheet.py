# SPDX-License-Identifier: GPL-3.0-or-later
"""Render isolated, palette-locked PNGs. All render settings live on a scene copy."""
import bpy,math,tempfile,json
import numpy as np
from bpy_extras.io_utils import ExportHelper
from contextlib import contextmanager
from pathlib import Path
from . import aperture,pixelart

def load_file(path):
    image=bpy.data.images.load(str(path),check_existing=False)
    try:
        image.colorspace_settings.name='Non-Color'
        buf=np.empty((image.size[1],image.size[0],4),np.float32)
        image.pixels.foreach_get(buf.ravel())
    finally:bpy.data.images.remove(image)
    return buf

def isolate(temp,source,selected):
    if temp.collection==source.collection:raise ValueError('无法建立独立场景')
    hide={'MESH','FONT','CURVE','SURFACE','META','POINTCLOUD','VOLUME','GREASEPENCIL','CURVES'}
    keep=[o for o in source.objects if o in selected or (o.type not in hide and not o.instance_collection)]
    # The master collection of a scene copy is private. Never unlink objects
    # inside the artist's child collections or toggle their render visibility.
    for obj in list(temp.collection.objects):
        if obj not in keep:temp.collection.objects.unlink(obj)
    for obj in keep:
        if temp.collection.objects.get(obj.name)!=obj:temp.collection.objects.link(obj)
    for child in list(temp.collection.children):temp.collection.children.unlink(child)

@contextmanager
def temporary(context,selected,only,limit=1600):
    scene=context.scene
    layer=context.view_layer
    name=layer.name
    if not scene.camera:raise ValueError('请指定相机并检查取景')
    if scene.render.engine not in {'CYCLES','BLENDER_EEVEE'}:raise ValueError('精灵导出支持 EEVEE 或 Cycles')
    if scene.render.use_multiview:raise ValueError('请先切换为单视图')
    if abs(scene.render.pixel_aspect_x-scene.render.pixel_aspect_y)>.0001:raise ValueError('精灵导出需要正方形像素')
    frame=scene.frame_current;sub=scene.frame_subframe
    temp=scene.copy()
    changed=False
    result=next((image for image in bpy.data.images if image.type=='RENDER_RESULT'),None)
    slot=None
    try:
        if result is not None:
            slots=result.render_slots
            slot=slots.active_index
            label='Dawn Ink'
            index=next((i for i,ss in enumerate(slots) if ss.name==label),None)
            if index is None:
                index=len(slots)
                extra=slots.new(name=label)
                if extra:extra.name=label
            if index<len(slots):slots.active_index=index
        temp.name='DI · 透明精灵临时场景'
        if only:isolate(temp,scene,selected)
        r=temp.render
        r.film_transparent=True
        r.use_compositing=False
        r.use_sequencer=False
        r.use_border=False
        r.use_file_extension=True
        r.image_settings.file_format='PNG'
        r.image_settings.color_depth='8'
        r.image_settings.color_mode='RGBA'
        r.image_settings.compression=9
        r.dither_intensity=0.
        if hasattr(r,'use_motion_blur'):r.use_motion_blur=False
        r.resolution_percentage=min(r.resolution_percentage,max(1,int(100*limit/max(r.resolution_x,r.resolution_y))))
        if max(r.resolution_x,r.resolution_y)*r.resolution_percentage>409600:
            raise ValueError('源画幅过大，请临时降低输出尺寸')
        for layer0 in temp.view_layers:layer0.use=(layer0.name==name)
        if not temp.view_layers.get(name):raise ValueError('临时视图层不可用')
        yield temp,name
    finally:
        changed=(temp.frame_current!=frame or temp.frame_subframe!=sub or scene.frame_current!=frame or scene.frame_subframe!=sub)
        bpy.data.scenes.remove(temp)
        if slot is not None:result.render_slots.active_index=slot
        if changed:scene.frame_set(frame,subframe=sub)
        layer.update()

def make_blocks(samples,options,region=None):
    h,n,ink,detail=options
    blocks=[]
    for image,marks in samples:
        image=load_file(image) if isinstance(image,Path) else image
        area=region or pixelart.bounds(image)
        grid=pixelart.grid(image,h,ink is not None,area)
        if detail and marks:grid=pixelart.features(grid,image,marks,area,ink is not None)
        blocks.append(grid)
    return blocks

def sheet_limits(n,cols,height,width=1):
    cols=max(1,min(n,int(cols)))
    rows=math.ceil(n/cols)
    if max(height*rows,width*cols)>16384:
        raise ValueError('图集单边超过 16384 px，请调整列数或降低高度')
    if (height*rows)*(width*cols)>16777216:
        raise ValueError('图集超过 1600 万像素，请减少帧数或降低高度')
    return cols,rows

def bake_sheet(blocks,options,cols,stable=True):
    h,n,ink,detail=options
    height,width=blocks[0][1].shape
    cols,rows=sheet_limits(len(blocks),cols,height,width)
    pixels=np.zeros((height*rows,width*cols,4),np.uint8)
    source=[]
    for grid,mask in blocks:
        if mask.shape!=(height,width):raise ValueError('帧尺寸不一致')
        chosen=grid[mask]
        stride=max(1,len(chosen)*len(blocks)//240000)
        source.append(chosen[::stride])
    pal=pixelart.fit(np.concatenate(source,axis=0),n-int(ink is not None))
    results=[pixelart.finish(block,n,ink,pal) for block in blocks]
    if stable:
        results=pixelart.hold_flicker(results,[block[1]for block in blocks])
    for j,result in enumerate(results):
        a=width*(j%cols)
        b=height*(rows-1-j//cols)
        pixels[b:b+height,a:a+width]=result
    return pixels,(width,height)

def schedule(scene,sequence=True):
    s=scene.dawn_ink
    step=s.sprite_step if sequence else 1
    n=s.sprite_frames if sequence else 1
    source=list(range(scene.frame_current,scene.frame_current+n*step,step))
    if sequence and source[-1]>scene.frame_end:
        raise ValueError('图集到第 %d 帧，超出结束帧 %d，请提前起点或降低帧数/间隔'%(source[-1],scene.frame_end))
    sheet_limits(n,s.sprite_columns,s.pixel_height)
    return source,scene.render.fps/max(.00001,scene.render.fps_base)/step

def index(path,cell,cols,schedule):
    frames,fps=schedule
    w,h=cell
    cols,rows=sheet_limits(len(frames),cols,h,w)
    items=[dict(frame=i,source_frame=f,x=i%cols*w,y=i//cols*h,w=w,h=h) for i,f in enumerate(frames)]
    return json.dumps(dict(version=1,file=path.name,cell=list(cell),columns=cols,rows=rows,
        frames=len(frames),fps=round(fps,8),length=round(len(frames)/fps,8),alpha='straight',
        origin='top-left',layout='row-major',rects=items),indent=2,ensure_ascii=False).encode('utf8')

def export(context,sequence):
    scene=context.scene;win=context.window_manager
    s=scene.dawn_ink
    ob=context.active_object
    selected=[o for o in context.selected_objects if o.type=='MESH' and not o.hide_render]
    if s.sprite_isolate and not selected:raise ValueError('请选中一个或多个可渲染的网格')
    timeline,_=schedule(scene,sequence)
    n=len(timeline)
    columns=s.sprite_columns if sequence else 1
    stable=s.sprite_stable
    if sequence and ob and ob.dawn_ink_act.get('di_take'):
        raise ValueError('请先把十秒试镜保存为动作，再从时间轴导出图集')
    options=(s.pixel_height,s.sprite_colors,tuple(s.sprite_ink_color) if s.sprite_ink else None,s.sprite_face)
    win.progress_begin(0,n+2)
    try:
        with tempfile.TemporaryDirectory(prefix='dawn-ink-sprite-') as folder:
            shots=[];union=[]
            with temporary(context,selected,s.sprite_isolate) as (view,name):
                for j,f in enumerate(timeline):
                    # Blender can synchronise an explicitly named render
                    # scene to the caller's time. Set both and restore on exit.
                    if sequence:
                        scene.frame_set(f)
                        view.frame_set(f)
                    path=Path(folder)/('%04d.png'%j)
                    view.render.filepath=str(path)
                    with context.temp_override(scene=view,view_layer=view.view_layers[name]):
                        result=bpy.ops.render.render(scene=view.name,write_still=True)
                    if sequence and view.frame_current!=f:raise ValueError('渲染帧号被外部设置改动，已停止写入')
                    if result!={'FINISHED'} or not path.is_file():raise ValueError('精灵导出已中止')
                    image=load_file(path)
                    h,w=image.shape[:2]
                    anchors=None
                    if s.sprite_face and ob and ob.type=='MESH' and (not s.sprite_isolate or ob in selected):
                        with context.temp_override(scene=view,view_layer=view.view_layers[name]):
                            anchors=aperture.marks(context,ob,w,h)
                    union.append(pixelart.bounds(image))
                    shots.append((path,anchors))
                    win.progress_update(j+1)
            left,bottom,right,top=zip(*union)
            whole=(min(left),min(bottom),max(right),max(top))
            if whole==(0,0,w,h) and s.sprite_isolate:
                raise ValueError('主体铺满全图，请检查相机、背景和所选物体')
            pad=int(options[2] is not None)
            width=max(1,round((whole[2]-whole[0])*(options[0]-2*pad)/(whole[3]-whole[1])))+2*pad
            sheet_limits(n,columns,options[0],width)
            blocks=make_blocks(shots,options,whole if sequence else None)
            win.progress_update(n+1)
            return bake_sheet(blocks,options,columns,stable)
    finally:win.progress_end()

class DAWNINK_OT_sprite(bpy.types.Operator,ExportHelper):
    """按相机取景导出透明 PNG。按当前帧或从当前帧开始，图集全程锁定取景和色板。不会覆盖已有文件"""
    bl_idname='dawn_ink.export_sprite'
    bl_label='导出 2D 精灵'
    filename_ext='.png'
    filter_glob:bpy.props.StringProperty(default='*.png',options={'HIDDEN'})
    sequence:bpy.props.BoolProperty(name='按时间轴导出图集',default=False,options={'HIDDEN'})
    def invoke(self,context,event):
        self.filepath='//Dawn-Ink-'+('Sheet-'if self.sequence else 'Sprite-')+str(context.scene.dawn_ink.pixel_height)+'.png'
        return ExportHelper.invoke(self,context,event)
    def execute(self,context):
        try:
            path=Path(bpy.path.abspath(self.filepath))
            if path.suffix.lower()!='.png' or not path.parent.is_dir():raise ValueError('请选择现有目录并输入 PNG 文件名')
            s=context.scene.dawn_ink
            extra=path.with_suffix('.json') if self.sequence and s.sprite_index else None
            if path.exists() or (extra and extra.exists()):raise FileExistsError()
            timing=schedule(context.scene,self.sequence)
            cols=s.sprite_columns
            pixels,cell=export(context,self.sequence)
            files=[(path,pixelart.write_png(pixels))]
            if extra:files.append((extra,index(path,cell,cols,timing)))
            created=[]
            try:
                for dst,buf in files:
                    with dst.open('xb') as f:
                        created.append(dst)
                        f.write(buf)
            except OSError:
                for dst in created:
                    try:dst.unlink()
                    except OSError:pass
                raise
            self.report({'INFO'},'已导出 · 每格 %d × %d  ·  %s'%(*cell,path.name))
            return {'FINISHED'}
        except FileExistsError:
            self.report({'WARNING'},'文件已经存在，请另取文件名')
        except Exception as e:
            self.report({'WARNING'},str(e)[:138])
        return {'CANCELLED'}

def draw(l,s):
    box=l.box()
    box.prop(s,'sprite_fold',text='透明 PNG 与序列图集',icon='TRIA_DOWN' if s.sprite_fold else 'TRIA_RIGHT',emboss=False)
    if not s.sprite_fold:return
    box.prop(s,'sprite_colors',slider=True)
    row=box.row(align=True)
    row.prop(s,'sprite_ink')
    if s.sprite_ink:row.prop(s,'sprite_ink_color',text='')
    box.prop(s,'sprite_face')
    box.prop(s,'sprite_isolate')
    box.operator('dawn_ink.export_sprite',text='当前帧 · %d px 透明 PNG'%s.pixel_height,icon='IMAGE_DATA').sequence=False
    r=box.row(align=True)
    r.prop(s,'sprite_frames',text='帧数')
    r.prop(s,'sprite_step',text='间隔')
    r.prop(s,'sprite_columns',text='列')
    box.prop(s,'sprite_stable')
    box.prop(s,'sprite_index')
    export_row=box.column(align=True)
    try:
        frames,fps=schedule(s.id_data)
        export_row.label(text='%d → %d 帧  ·  %g fps  ·  %.2f 秒'%(frames[0],frames[-1],round(fps,3),len(frames)/fps))
    except ValueError as e:
        box.label(text=str(e).split('，请')[0],icon='ERROR')
        export_row.enabled=False
    export_row.operator('dawn_ink.export_sprite',text='从当前帧导出图集',icon='RENDER_ANIMATION').sequence=True
    box.label(text='按相机取景，导出时锁定尺寸和色板')
    box.label(text='表情保护与独立线色仅用于透明导出')
