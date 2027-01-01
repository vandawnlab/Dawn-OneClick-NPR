# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender-facing board cache and reversible scene insertion."""
import bpy,hashlib,json,math,tempfile,uuid
import numpy as np
from pathlib import Path
from mathutils import Vector
from . import aiboard,aiplan,aiworker,aiatlas,aivolume,miniui,miniview as mv,minifile,miniform as mf,sdf2,minisource as ms,assembled,assembly

def digest(blob):return hashlib.sha256(blob).hexdigest()

def location(pref):
    if pref:
        if pref.startswith('//') and not bpy.data.filepath:
            raise ValueError('未保存的场景请使用绝对输出路径')
        p=Path(bpy.path.abspath(pref))
    elif bpy.data.filepath:
        p=Path(bpy.data.filepath).parent/'DawnInk-AI'
    else:
        try:p=Path(bpy.utils.extension_path_user(__package__,path='DawnInk-AI',create=True))
        except Exception as exc:raise ValueError('请选择本地保存目录')from exc
    if not p.is_absolute() or str(p).startswith(('\\\\','//')):raise ValueError('请选择本机绝对路径')
    p.mkdir(parents=True,exist_ok=True)
    return p

def selected(C):
    ob=C.active_object
    root=mv.root_of(ob)
    if root:ob=C.scene.objects.get(root.get('_di_source_name',''))
    return ob if ob and ob.type in {'ARMATURE','EMPTY','MESH'} else None

def prepare(C,s):
    ob=selected(C)
    if ob is None or C.mode!='OBJECT':raise ValueError('请选择全身角色或它的骨架')
    mode=s.mode
    parts=assembly.group(C,ob)
    src=assembled.data(C,parts)
    if not src['human'] and not any(q[0]=='FACE' for q in src['slots']):
        from . import signals
        if not signals.rig_features(assembly.armature(parts[0])):
            raise ValueError('AI 画稿针对人形。道具、机甲和动物请用「小人 → 一次生成三款」保留原形')
    pair=aiboard.render(parts[0],mode,src)
    board,guide,details=pair
    if details['missing']:raise ValueError('原模型有无法读取的贴图，请先补齐')
    aiworker.check_job(dict(mode=mode,quality=s.quality,model=s.model,traits=details['traits']),(board,guide))
    root=location(s.folder)
    folder=Path(tempfile.mkdtemp(prefix='Ink-'+mode+'-',dir=str(root)))
    (folder/'reference.png').write_bytes(board)
    (folder/'layout.png').write_bytes(guide)
    (folder/'prompt.txt').write_text(aiplan.prompt(mode,details['traits']),encoding='utf8')
    return dict(folder=folder,mode=mode,scene=C.scene.session_uid,ob=ob.session_uid,name=ob.name,
                boards=(board,guide),info=details,png=None,last=None,submitted=False,
                signature=assembly.fingerprint(parts),count=len(parts),frame=C.scene.frame_current)

def verify(C,s,batch,need_files=False):
    if not batch or batch.get('scene')!=C.scene.session_uid or batch.get('mode')!=s.mode:
        raise ValueError('请在当前场景重新生成参考预览')
    ob=selected(C)
    if ob is None or ob.session_uid!=batch['ob']:raise ValueError('活动角色已切换，请重新选择或生成参考预览')
    if batch.get('signature') and (batch.get('frame')!=C.scene.frame_current or
            assembly.fingerprint(assembly.group(C,ob))!=batch['signature']):
        raise ValueError('部件、帧或材质范围已改变，请重新检查参考预览')
    if need_files:
        folder=batch['folder']
        for key,raw in zip(('reference.png','layout.png'),batch['boards']):
            f=folder/key
            if f.stat().st_size!=len(raw) or digest(f.read_bytes())!=digest(raw):raise ValueError('预览文件已被修改，请重新生成')
        if (folder/'prompt.txt').read_text(encoding='utf8')!=aiplan.prompt(s.mode,batch['info']['traits']):raise ValueError('提示文本有变，请重新生成预览')
    return ob

def store_response(batch,meta,status,png):
    aiworker.dimensions(png)
    folder=batch['folder']
    target=folder/'turnaround.png'
    if target.exists():target=folder/('turnaround-'+uuid.uuid4().hex[:8]+'.png')
    with target.open('xb')as fp:fp.write(png)
    batch['png']=target
    batch['last']=digest(png)
    audit=dict(model=meta['model'],quality=meta['quality'],mode=meta['mode'],size=aiplan.RESOLUTION,
               traits=meta.get('traits',[]),images_in=[digest(b)for b in batch['boards']],image_out=digest(png),usage=status.get('usage',{}))
    with (target.with_suffix('.json')).open('x',encoding='utf8')as fp:json.dump(audit,fp,indent=2)
    return target

def read(f,checksum=None):
    if f.stat().st_size>aiworker.MAX_PNG:raise ValueError('PNG 图集超过 24 MB')
    raw=f.read_bytes()
    if checksum and checksum!=digest(raw):raise ValueError('结果文件有变，请通过导入功能重新载入')
    try:w,h=aiworker.dimensions(raw)
    except ValueError:raise ValueError('请提供 8 位或 16 位的 PNG 多视图图集') from None
    image=bpy.data.images.load(str(f),check_existing=False)
    try:
        if tuple(image.size)!=(w,h):raise ValueError('图集解码尺寸有误')
        original=sdf2.pixels(image)
        if image.is_float:original[:,:,:3]=ms.srgb(original[:,:,:3])
        if not np.isfinite(original).all():raise ValueError('图集像素无效')
        return np.rint(np.clip(original[::-1],0.,1.)*255).astype(np.uint8),digest(raw)
    finally:bpy.data.images.remove(image,do_unlink=True)

def construct(C,path,mode,source=None,checksum=None):
    # Do the full conversion and validate all payloads before creating scene data.
    rgba,sig=read(path,checksum)
    cases,boxes=aiatlas.process(rgba,mode)
    from . import identity,trailfit
    parts=assembly.group(C,source) if source else []
    curve=identity.tail_points(parts[0],assembled.data(C,parts)) if parts else None
    results={k:trailfit.build(k,v,curve) for k,v in cases.items()}
    from . import puppet
    arm,bones=puppet.candidate(parts)
    bind=bool(arm and C.scene.dawn_ink.follow_dance and not puppet.identify_gaps(bones))
    if bind:results={k:puppet.articulate(pkg)for k,pkg in results.items()}
    for k,p in results.items():minifile.decode(minifile.encode(p))
    sc=C.scene
    if source:
        low,high=assembly.bounds(parts)
        sz=high.z-low.z
        if not math.isfinite(sz) or sz<1.e-6:raise ValueError('角色高度无效')
        base=Vector((high.x+.61*sz,.5*(low.y+high.y),low.z))
    else:
        sz=1.55;base=sc.cursor.location.copy()
    for ob in sc.objects:
        if ob.type=='EMPTY' and ob.get('_di_voxel') and abs(ob.location.y-base.y)<sz:
            base.x=max(base.x,ob.location.x+sz*1.15)
    batch=uuid.uuid4().hex
    roots=[]
    try:
        for i,(k,p)in enumerate(results.items()):
            offset=base+Vector((i*1.07*sz,0.,0.))
            name=mf.STYLES[k]+' · 多视图'
            if source:name+=' · '+source.name[:8]
            r,items=mv.spawn(sc,p,name,offset,sz)
            roots.append(r)
            if bind:puppet.attach(C,sc,r,items,p[0],arm,bones,parts)
            r['_di_grid_batch']=batch
            r['_di_source_name']=source.name if source else ''
            r['_di_turn_mode']=mode
            r['_di_mesh_count']=len(parts)
            if p[0].get('rigid_tail'):r['_di_tail_cells']=p[0]['rigid_tail']
            r['_di_sheet_sha256']=sig
        middle=base+Vector(((len(roots)-1)*.535*sz,0,sz*.5))
        miniui.focus(C,roots[len(roots)//2],len(roots)*sz,middle,'TRIO' if len(roots)>1 else True)
    except Exception:
        for r in roots:
            g=r.users_collection[0]
            for ob in list(g.objects):bpy.data.objects.remove(ob,do_unlink=True)
            bpy.data.collections.remove(g)
        raise
    return roots,len(boxes)
