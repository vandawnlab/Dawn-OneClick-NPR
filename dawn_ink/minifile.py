# SPDX-License-Identifier: GPL-3.0-or-later
"""Small, data-only grid payload. No pickle, arbitrary objects or file paths."""
import base64, zlib, json
import numpy as np
from . import minipixels as mp, miniform as mf
CAP=4_000_000
LIMB_KEYS={k+s for k in ('fore','hand','shin','shoe') for s in 'LR'}
def document(pkg):
    cut,arr,colors,index=pkg
    if isinstance(cut,str):
        cut=dict(grid=mf.SIZES[cut],kind=cut,bottom={'CAMPUS':2,'PUFF':6,'DETAIL':3}[cut],pivots=mf.pivots(cut),ink=True)
    base={k:cut[k] for k in ('grid','kind','bottom','pivots')}
    if cut.get('shape'):base['shape']=True
    if cut.get('gaze'):base['gaze']=list(cut['gaze'])
    if cut.get('rigid_tail'):base['rigid_tail']=int(cut['rigid_tail'])
    if cut.get('iris'):base['iris']=list(cut['iris'])
    if len(colors)>254:raise ValueError('小人的自定义色板请控制在 254 色以内')
    base.update(schema=1,rgb=[bytes(c[:3]).hex() for c in colors],
                edge=index['edge'],line=index['line'],ink=bool(cut.get('ink',False)),parts={})
    if cut.get('articulated'):base['schema']=2
    for name,(points,col) in arr.items():
        first=np.rint(points).astype(np.int16)+[96,96,0]
        if np.min(first)<0 or np.max(first)>254:raise ValueError('体素坐标超出可用范围')
        side=cut.get('facets',{}).get(name)
        if side is None:side=np.full(len(points),-1,np.int16)
        buf=np.column_stack((first,side,col.T)).astype(np.uint8)
        base['parts'][name]=dict(w=buf.shape[1],data=base64.b64encode(buf.tobytes()).decode('ascii'))
        directional=cut.get('directional',{}).get(name)
        if directional is not None:
            if directional.shape!=(6,len(points)):raise ValueError('多视图的体素色号数不正确')
            base['parts'][name]['faces6']=base64.b64encode(directional.astype(np.uint8).tobytes()).decode('ascii')
        washes=cut.get('obliques',{}).get(name)
        if washes is not None:
            if washes.shape not in ((2,1,len(points)),(2,5,len(points))):raise ValueError('斜面色板维度不正确')
            base['parts'][name]['qtr']=base64.b64encode(washes.astype(np.uint8).tobytes()).decode('ascii')
    return base

def encode(pkg):
    text=json.dumps(document(pkg),separators=(',',':')).encode('utf8')
    if len(text)>CAP:raise ValueError('小人数据过大')
    return base64.b64encode(zlib.compress(text,6)).decode('ascii')

def decode(payload):
    if not isinstance(payload,str) or len(payload)>CAP*2:raise ValueError('数据大小异常')
    dec=zlib.decompressobj()
    text=dec.decompress(base64.b64decode(payload,validate=True),CAP+1)
    if not dec.eof or dec.unused_data or len(text)>CAP:raise ValueError('数据不完整或超限')
    obj=json.loads(text)
    if obj['schema']not in (1,2) or obj['kind'] not in mf.SIZES or obj['grid'] not in (48,64,96,128,192):
        raise ValueError('像素格式不兼容')
    if type(obj['grid']) is not int or type(obj['bottom']) is not int or not 0<=obj['bottom']<obj['grid']//2:raise ValueError('原点不正确')
    base=set(mf.pivots(obj['kind']))
    names=set(obj['pivots'])
    if obj['schema']==2:
        if obj.get('shape') or not base<=names or names-base-LIMB_KEYS or not (names-base)<=set(obj['parts']):
            raise ValueError('绑定版的分件不完整')
    elif names!=base:raise ValueError('分件枢轴不完整')
    for p in obj['pivots'].values():
        if not isinstance(p,list) or len(p)!=3 or any(type(v) not in (int,float) or not -192<=v<=192 for v in p):
            raise ValueError('分件轴心无效')
    if not isinstance(obj['rgb'],list) or not 1<=len(obj['rgb'])<=254:raise ValueError('色板错误')
    colours=np.array([[*bytes.fromhex(s),255] for s in obj['rgb']],np.uint8)
    if not 1<=len(colours)<255 or colours.shape[1]!=4:raise ValueError('色卡错误')
    index={'edge':int(obj['edge']),'line':int(obj['line'])}
    if min(index.values())<0 or max(index.values())>=len(colours):raise ValueError('描边色号错误')
    meta={k:obj[k] for k in ('kind','grid','bottom','pivots','ink')};meta['facets']={}
    if obj['schema']==2:meta['articulated']=True
    if obj.get('iris'):
        v=obj['iris']
        if len(v)!=10 or any(type(x)!=int or not 0<=x<meta['grid'] for x in v[:4]) or any(not isinstance(x,str) or len(x)!=6 or len(bytes.fromhex(x))!=3 for x in v[4:]):
            raise ValueError('表情定位无效')
        meta['iris']=list(v)
        if obj.get('gaze'):
            g=obj['gaze']
            if len(g)!=2 or any(not isinstance(c,str) or len(c)!=6 or len(bytes.fromhex(c))!=3 for c in g):raise ValueError('瞳色色号无效')
            meta['gaze']=list(g)
    arr={};count=0
    for key,d in obj['parts'].items():
        if key not in names or d['w'] not in (5,9):raise ValueError('无效的分件')
        matrix=np.frombuffer(base64.b64decode(d['data'],validate=True),np.uint8).reshape(-1,d['w'])
        count+=len(matrix)
        if count>150000 or d['w']==9 and key!='head':raise ValueError('小人分件超出范围')
        if d.get('faces6'):
            idx=np.frombuffer(base64.b64decode(d['faces6'],validate=True),np.uint8)
            if len(idx)!=6*len(matrix) or np.any((idx>=len(colours))&(idx!=255)):
                raise ValueError('多视图体素数据不匹配')
            meta.setdefault('directional',{})[key]=idx.reshape(6,-1)
        if d.get('qtr'):
            q=np.frombuffer(base64.b64decode(d['qtr'],validate=True),np.uint8)
            if len(q) not in (len(matrix)*2,len(matrix)*10) or not len(q) or q.max()>=len(colours):
                raise ValueError('斜面色号错误')
            meta.setdefault('obliques',{})[key]=q.reshape(2,-1,len(matrix))
        side=matrix[:,3].astype(np.int16);side[side==255]=-1
        if not len(matrix) or max(int(np.max(side)),int(matrix[:,4:].max()))>=len(colours):raise ValueError('非法颜色索引')
        meta['facets'][key]=side
        cells=matrix[:,:3].astype(np.float32)-np.array([96,96,0],np.float32)
        arr[key]=(cells,matrix[:,4:].T)
    if not arr:raise ValueError('没有角色网格')
    if obj.get('shape'):
        if set(arr)!={'body'} or any(obj.get(k)for k in ('iris','gaze','rigid_tail'))or meta.get('directional'):
            raise ValueError('保形体素数据不兼容')
        meta['shape']=True
    if meta.get('directional'):
        if set(meta['directional'])!=set(arr) or obj.get('iris') or meta.get('obliques'):
            raise ValueError('方向贴图缺少分件或存在冲突')
    if 'rigid_tail'in obj:
        count=obj['rigid_tail']
        t=meta.get('directional',{}).get('trail')
        if (t is None or type(count)!=int or not 0<count<=t.shape[1] or
                np.any(t[:,-count:]!=255) or np.any((t[:,:-count]==255).all(0))):
            raise ValueError('尾部体素标记与色号不匹配')
        meta['rigid_tail']=count
    return meta,arr,colours,index

def pieces(pkg):
    meta,arrays,rgb,_=pkg
    palette=[bytes(c[:3]).hex()for c in rgb]
    parts={};facets={};variants={e:{} for e in mp.MOODS[1:]}
    for key,(xyz,lookup)in arrays.items():
        vox={}
        tangent=meta.get('facets',{}).get(key)
        for i,coord in enumerate(xyz.astype(int).tolist()):
            pt=tuple(coord)
            vox[pt]=palette[lookup[0,i]]
            if tangent is not None and tangent[i]>=0:facets[pt]=palette[tangent[i]]
            for j in range(1,len(lookup)):
                if lookup[0,i]!=lookup[j,i]:variants[mp.MOODS[j]][pt]=palette[lookup[j,i]]
        parts[key]=vox
    return parts,{s:s for s in palette},variants if any(variants.values()) else None,facets
