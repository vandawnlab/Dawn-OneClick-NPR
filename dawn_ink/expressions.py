# SPDX-License-Identifier: GPL-3.0-or-later
"""Facial shading in the head's local frame. The original Key remains read-only
during shading. One packed atlas holds signed changes to both light directions.
Slider values are read by native, simple Blender drivers, including in F12."""
import hashlib, json, re, unicodedata
import bpy
import numpy as np
from . import headframe, sdf2, portrait, tune
from .shaders import put

VERSION='emote-06a'
TILE=168
PAD=5
ORDER=('L','R','SMILE','OPEN','WIDE','FOCUS','ROUND','SAD','RISE')
LABELS=('画左闭眼','画右闭眼','笑肌','下唇与下颌','睁大眼','眉间','收唇','蹙眉','抬眉')
def norm(name):
    s=unicodedata.normalize('NFKC',name).strip().lower()
    return re.sub(r'[\s_.\-→]+','',s)

# Names are matched exactly. Verify actual affected vertices before using
# a channel. Never rely on the model's convention for character left/right.
ALIASES={
    'BLINK':'まばたき 瞬き 眨眼 闭眼 閉眼 blink eyeblink eyesclosed eyeclose eyesclose',
    'JOY':'笑い 笑い2 笑眼 眼笑 眯眼 eyesmile closehappy',
    'WINK':'ウィンク ウインク ウィンク右 ウインク右 ウィンク2 ウィンク2右 ウィンク左 ウィンク2左 wink winkl winkr winkright winkleft 闭左眼 闭右眼 左眨眼 右眨眼 左闭眼 右闭眼 瞬き右 瞬き左 eyeblinkleft eyeblinkright eyeblinkl eyeblinkr blinkl blinkr blinkleft blinkright',
    'SQUINT':'喜び 喜び2 慈愛 慈愛2 じと目 ジト目 squint eyesquintleft eyesquintright eyesquintl eyesquintr',
    'SMILE':'口角上げ にやり にやり2 にやり3 嘴角上扬 嘴角上揚 微笑 笑 smile mouthsmile smilel smiler mouthsmileleft mouthsmileright mouthsmilel mouthsmiler い い2',
    'OPEN':'あ あ2 え え2 え3 口下 大口 开口 张嘴 口开 口開 嘴巴张开 あいうえお a aa ah jawopen mouthopen vrcvAA visemeaa',
    'LAUGH':'ワ ワ1 ワ2 えー 开心笑 大笑 开怀 laugh grin',
    'ROUND':'お お2 う おー 口すぼめ 嘟嘴 喔 o oh u mouthfunnel mouthpucker visemeO',
    'WIDE':'びっくり 驚かす 惊讶 驚き 睁大眼 眼睛大 surprise surprised eyewide eyewidel eyewider eyewideleft eyewideright',
    'FOCUS':'怒り 怒り右 怒り左 怒り目 真面目 真面目左 真面目右 キリッ 生气 严肃 serious angry browdownleft browdownright browdownl browdownr',
    'SAD':'困る 困る左 困る右 悲しい 心配する 哭 哀 困惑 sad worried',
    'RISE':'上 上左 上右 眉上 抬眉 browinnerup browouterupleft browouterupright にこり にこり左 にこり右'
}
NAMES={norm(n):tag for tag,words in ALIASES.items() for n in words.split()}
def bucket(name):return NAMES.get(norm(name))
def source(ob):
    if not ob or ob.type!='MESH':return None
    k=ob.data.shape_keys
    return k if k and k.use_relative else None
def recognized(ob):
    key=source(ob)
    return [] if not key else [(b,bucket(b.name))for b in key.key_blocks if b!=key.reference_key and bucket(b.name)]

def delta_for(key,ids,axes,span):
    # Read only the face subset. Respect the per-key vertex group mask below.
    a=np.array([key.data[i].co[:] for i in ids],dtype=np.float32)
    b=np.array([key.relative_key.data[i].co[:] for i in ids],dtype=np.float32)
    return ((a-b)@axes)/span
def detect(ob,fit,s):
    key=source(ob)
    if not key:return None
    front=np.array(headframe.FRONTS[s.sdf_front],dtype=np.float32)
    axes=np.array([(-front[1],front[0],0.),(0.,0.,1.),front],np.float32).T
    centers=np.array([p.center[:] for p in ob.data.polygons if p.material_index==fit['slot']],np.float32)@axes
    span=np.ptp(centers,axis=0);span[2]=span[0]
    # Some PMX rigs move eyebrows on their own material with a static
    # forehead. Probe just the upper facial strip and named brow/lash slots.
    brow_slots=[i for i,r in enumerate(ob.material_slots) if r.material and
                re.search(r'眉|brow',r.material.name,re.I)]
    brows=sorted({j for poly in ob.data.polygons if poly.material_index in brow_slots for j in poly.vertices})
    if brows:
        uv=(np.asarray([ob.data.vertices[j].co[:]for j in brows])@axes-centers.min(0))/span
        brows=[j for j,pt in zip(brows,uv) if .076<pt[0]<.924 and fit['eye_y']-.036<pt[1]<fit['eye_y']+.268]
    ids=fit['indices']
    base=fit['geometry']
    eyes=fit['eye_y']; mouth=fit['mouth']
    lists={k:[]for k in ORDER}
    best={}
    measured={}
    for b,tag in recognized(ob):
        if b.relative_key is None or len(b.data)!=len(ob.data.vertices):continue
        d=delta_for(b,ids,axes,span)
        if b.vertex_group:
            grp=ob.vertex_groups.get(b.vertex_group)
            if grp:
                w=[next((g.weight for g in ob.data.vertices[i].groups if g.group==grp.index),0.)for i in ids]
                d*=np.asarray(w,np.float32)[:,None]
        mag=np.linalg.norm(d,axis=1)
        # Discard placeholder keys and unrelated, isolated vertices.
        active=mag>.00075
        if not np.isfinite(d).all():continue
        if active.sum()<4 and brows and tag in {'FOCUS','SAD','RISE'} and not b.vertex_group:
            db=delta_for(b,brows,axes,span)
            sizes=np.linalg.norm(db,axis=1)
            if (sizes>.002).sum()>=4:
                w=float(np.quantile(sizes[sizes>.002],.8))
                lists[tag].append((b.name,round(min(1.,w/.021),3)))
                mask=(abs(base[:,0]-.5)<.38)&(abs(base[:,1]-eyes-.105)<.084)
                if mask.sum() and tag not in best:
                    best[tag]=(.001,b.name,np.zeros_like(d),mask,w)
                measured[b.name]=int((sizes>.002).sum())
        if active.sum()<4:continue
        mask=active & (abs(base[:,0]-.5)<.465)
        blink=tag in {'BLINK','JOY','WINK','SQUINT','WIDE'}
        lip=tag in {'OPEN','SMILE','ROUND','LAUGH'}
        if blink:mask&=abs(base[:,1]-eyes)<.161
        elif lip:mask&=(abs(base[:,1]-mouth)<.182)&(abs(base[:,0]-.5)<.255)
        else:mask&=(base[:,1]>eyes-.071)&(base[:,1]<eyes+.302)
        if mask.sum()<4:continue
        def use(zone,weight,priority=1.,select=mask):
            if weight<.04 or select.sum()<3:return
            disp=float(np.percentile(mag[select],88))
            if disp<.00094:return
            lists[zone].append((b.name,round(min(1.,max(.035,weight)),3)))
            score=priority*min(.15,disp)*float(select.sum())**.2
            if score>best.get(zone,(-1,))[0]:
                offset=d.copy()
                if zone in {'L','R'}:
                    # Suppress the opposite eye even for a two-eye base morph.
                    offset[base[:,0]>=.5 if zone=='L' else base[:,0]<.5]=0.
                best[zone]=(score,b.name,offset,select.copy(),disp)
        if tag in {'BLINK','JOY','WINK','SQUINT'}:
            for region,side in [('L',base[:,0]<.5),('R',base[:,0]>=.5)]:
                h=mask&side
                if h.sum()<3:continue
                r=min(1.,float(np.percentile(mag[h],92))/.045)
                use(region,r*(.54 if tag=='SQUINT' else 1.),1.6 if tag=='JOY' else 1.,h)
            if tag=='JOY':use('SMILE',.36,.1)
        elif tag in {'OPEN','LAUGH','ROUND'}:
            span_y=np.ptp(d[mask,1])
            use('OPEN',float(np.clip(span_y/.07,.08,1.)),1.8 if norm(b.name)=='あ' else .6)
            if tag=='ROUND':use('ROUND',1.)
            if tag=='LAUGH':use('SMILE',.87,.47)
        elif tag=='SMILE':
            use('SMILE',.56 if norm(b.name).startswith('い') else 1.,5. if norm(b.name) in ('口角上げ','にやり') else 1.)
        else:use(tag,1.,1.2 if norm(b.name) in ('怒り','びっくり') else 1.)
        measured[b.name]=int(mask.sum())
    if not best:return None
    return key,best,{k:sorted(v,key=lambda pair:-pair[1])[:12] for k,v in lists.items() if v},measured
def corrections(ob,fit,best,steps,power):
    """Reproject each representative morph, resweep the two hemispheres, then
    gently guide the contour around eyelids, lip corners, cheeks and brows.
    Subtract the neutral solution so painted edits stay on top of each pose."""
    side=TILE-2*PAD
    x=(np.arange(side,dtype=np.float32)[None,:]+.5)/side
    y=x.T
    def bell(cx,cy,sx,sy):
        return np.exp(-((x-cx)/sx)**2-((y-cy)/sy)**2)
    def both(cx,cy,sx,sy):
        return np.maximum(bell(cx,cy,sx,sy),bell(1.-cx,cy,sx,sy))
    neutral=sdf2.bake(fit,sdf2.surface(ob,fit,88),steps,power)[:,:,:2]
    out=np.full((512,512,4),.5,np.float32)
    out[:,:,3]=1.
    eye=fit['eye_y'];lip=fit['mouth'];nose=fit['ny']
    spacing=fit['eyes']*.5
    base=fit['geometry']
    for i,zone in enumerate(ORDER):
        if zone not in best:continue
        _,name,d,affected,mag=best[zone]
        deformed=dict(fit,geometry=base+d)
        target=sdf2.bake(deformed,sdf2.surface(ob,deformed,88),steps,power)[:,:,:2]
        numerical=np.stack([sdf2.resize(q,side) for q in (target-neutral).transpose(2,0,1)],axis=2)
        dy=float(np.median(d[affected,1]))
        loc=base[affected]+d[affected]
        u=float(np.quantile(np.abs(loc[:,0]-.5),.78))
        amp=float(np.clip(mag/.048,.34,1.12))
        if zone in {'L','R'}:
            cx=float(np.clip(np.median(loc[:,0]),.1,.90))
            cy=float(np.clip(np.median(loc[:,1]),eye-.076,eye+.06))
            cheek=bell(cx,cy-.067,.177,.098)
            line=bell(cx,cy+.008,.166,.045)
            art=amp*(.056*cheek-.019*line)
            lateral=np.clip((x-.5)*(-28. if zone=='L' else 28.),0.,1.)
            art*=lateral
            numerical*=lateral[:,:,None]
        elif zone=='SMILE':
            corners=float(np.clip(u,.077,.16))
            rise=float(np.clip(np.quantile(d[affected,1],.87),.0,.05))
            art=(.041+.43*rise)*both(.5-corners-.008,lip+.039+rise,.146,.076)
            art+=.026*both(.5-spacing,nose+.006,.142,.107)
            art-=.013*bell(.5,lip-.046,.11,.032)
        elif zone=='OPEN':
            opening=float(np.clip(np.ptp(d[affected,1]),.018,.17))
            cy=lip+min(-.012,dy)
            art=.033*bell(.5,cy,.179,.065+opening*.36)-.055*bell(.5,cy-opening*.47-.028,.104,.038)
            art+=.017*both(.324,cy+.001,.096,.079)
        elif zone=='WIDE':
            art=.055*both(.5-spacing,eye-.021,.194,.105)-.027*both(.5-spacing,eye+.127,.15,.064)
        elif zone=='FOCUS':
            art=-.046*both(.38,eye+.068,.138,.069)+.017*both(.297,eye-.055,.128,.088)
        elif zone=='ROUND':
            art=.032*bell(.5,lip+.006,.103,.085)-.033*both(.37,lip-.005,.074,.064)
        elif zone=='SAD':
            art=.038*both(.40,eye+.06,.135,.094)-.022*both(.28,eye-.101,.167,.07)
        else:
            art=.034*both(.5-spacing,eye+.114,.198,.076)
        # Feather all corrections. A pose can't cast cuts on a distant region.
        art*=np.clip((.55-np.abs(x-.50))*8.,0.,1.)
        control=art[:,:,None]+np.clip(numerical,-.026,.026)*.81
        # Enforce a single clean moving edge on unpainted, single-pose maps.
        for channel in range(2):
            orig=sdf2.resize(neutral[:,:,channel],side)
            tmp=orig+control[:,:,channel]
            if channel==1:tmp=tmp[:,::-1]
            tmp=.5*(np.minimum.accumulate(tmp,axis=1)+np.maximum.accumulate(tmp[:,::-1],axis=1)[:,::-1])
            if channel==1:tmp=tmp[:,::-1]
            control[:,:,channel]=tmp-orig
        r,c=divmod(i,3)
        tile=np.zeros((side,side,3),np.float32)
        tile[:,:,:2]=np.clip(.5+control/.28,0.,1.)
        tile[:,:,2]=np.clip(np.abs(art)*12.,0.,1.)
        out[r*TILE:(r+1)*TILE,c*TILE:(c+1)*TILE,:3]=np.pad(tile,((PAD,PAD),(PAD,PAD),(0,0)),mode='edge')
    return out

def prepare(ob,fit,s):
    if not s.face_act:return
    data=detect(ob,fit,s)
    if not data:return
    key,best,groups,measured=data
    h=hashlib.sha256()
    base=fit['image'].get('_di_base',fit['image'])
    h.update(repr((VERSION,base.get('_di_fit'),s.sdf_front,s.sdf_steps,round(s.sdf_shape,5))).encode())
    for k,v in sorted(best.items()):
        h.update(k.encode())
        h.update(np.round(v[2],6).astype('<f4').tobytes())
    code=h.hexdigest()[:20]
    atlas=next((img for img in bpy.data.images if not img.library and img.packed_file and
                img.get('_di_pose_atlas')==code and tuple(img.size)==(512,512)),None)
    if not atlas:
        atlas=sdf2.packed('DI · 表情距离场 '+code[:5]+' · '+fit['name'][:15],
            corrections(ob,fit,best,int(s.sdf_steps),s.sdf_shape))
        atlas['_di_pose_atlas']=code
        atlas['_di_basis']=json.dumps({k:v[1]for k,v in best.items()},ensure_ascii=False)
        atlas['_di_channels']=' '.join([z for z in ORDER if z in groups])
    fit['motion']=(key,atlas,groups,measured)

def weight(p,source,group,label,zone):
    """Only whitelisted scalar expressions with local variables. No imported
    key names or user text become executable shader or Python source."""
    n=p.node('ShaderNodeValue',label+' · 形态键权重')
    n.name='DI Expression '+zone
    n.outputs[0].default_value=0.
    driver=n.outputs[0].driver_add('default_value').driver
    terms=[]
    for j,(name,w) in enumerate(group):
        b=source.key_blocks[name]
        for prefix,field in [('v','value'),('m','mute')]:
            var=driver.variables.new()
            var.name=prefix+str(j)
            var.type='SINGLE_PROP'
            t=var.targets[0];t.id_type='KEY';t.id=source
            t.data_path=b.path_from_id(field)
        factor='' if w==1 else str(w)+'*'
        terms.append(factor+f'v{j}*(1-m{j})')
    driver.type='SCRIPTED'
    driver.expression='min(1,max(0,'+','.join(terms)+'))'
    if len(driver.expression)>251 or not driver.is_simple_expression:
        raise ValueError('表情控制表达式超出安全长度')
    return n.outputs[0]
def adjust(g,s,fit,left,right,x,y):
    if not fit or 'motion' not in fit:return left,right
    src,atlas,groups,measured=fit['motion']
    p=portrait.Graph(g,-4030,7600)
    m,v=p.math,p.vec
    found=g.nodes.get('DI Pose Delta')
    if found:
        dx,dy=found.outputs[:2]
    else:
        # The texture node and the native driver own these IDs. Avoid ID-valued
        # shader-tree properties, which are duplicated by EEVEE for compilation.
        g['_di_emote_count']=len(set(n for gr in groups.values()for n,w in gr))
        g['_di_emote_channels']=len(groups)
        # Only one blend for all three light samplers. The packed data is
        # independent of brush edits and can be shared between identical rigs.
        coord=v('SCALE',p.combine(m('MINIMUM',1.,m('MAXIMUM',0.,x)),m('MINIMUM',1.,m('MAXIMUM',0.,y))),(TILE-2*PAD-1)/512.)
        combined=None
        for i,(zone,label) in enumerate(zip(ORDER,LABELS)):
            if zone not in groups:continue
            factor=weight(p,src,groups[zone],label,zone)
            factor=m('MULTIPLY',factor,tune.val(g,s,'act_lip' if zone in {'SMILE','OPEN','ROUND'} else 'act_eye'))
            r,c=divmod(i,3)
            offset=((c*TILE+PAD+.5)/512.,(r*TILE+PAD+.5)/512.,0.)
            tex=p.node('ShaderNodeTexImage',label+' · 双侧距离修正')
            tex.image=atlas
            tex.extension='EXTEND'
            tex.interpolation='Linear'
            put(g,tex.inputs['Vector'],v('ADD',coord,offset))
            term=v('SCALE',v('SUBTRACT',tex.outputs[0],(.5,.5,0.)),factor)
            combined=term if combined is None else v('ADD',combined,term)
        weighted=v('SCALE',combined,m('MULTIPLY',.28,tune.val(g,s,'act_strength')))
        weighted=v('MAXIMUM',(-.083,-.083,0.),v('MINIMUM',weighted,(.095,.095,1.)))
        found=p.node('ShaderNodeSeparateXYZ','表情 · 左光与右光')
        found.name='DI Pose Delta'
        put(g,found.inputs[0],weighted)
        dx,dy=found.outputs[:2]
    return m('ADD',left,dx,'叠加左光表情'),m('ADD',right,dy,'叠加右光表情')
