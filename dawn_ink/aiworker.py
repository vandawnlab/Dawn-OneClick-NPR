# SPDX-License-Identifier: GPL-3.0-or-later
"""One user-confirmed OpenAI edit. Pure stdlib, no Blender calls or local file access.
Receives the exact two previews as bytes over stdin. Emits a bounded status + PNG.
The key never goes into the job, CLI arguments, output, project, or error strings.
"""
import os,sys,ssl,http.client,json,base64,secrets,struct,socket
from pathlib import Path
if __package__:
    from . import aiplan as plan
else:
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import aiplan as plan

ENDPOINT='api.openai.com'
ROUTE='/v1/images/edits'
MAX_INPUT=8*1024*1024
MAX_PNG=24*1024*1024
MAX_REPLY=34*1024*1024
SIG=b'\x89PNG\r\n\x1a\n'

def dimensions(data):
    if len(data)<33 or len(data)>MAX_PNG or data[:8]!=SIG or data[8:16]!=b'\0\0\0\rIHDR':
        raise ValueError('invalid_png')
    w,h=struct.unpack('!II',data[16:24])
    if w<300 or h<300 or max(w,h)>4096 or w*h>11000000 or data[16+8] not in (8,16):
        raise ValueError('invalid_size')
    if data[-8:-4]!=b'IEND':raise ValueError('short_png')
    return w,h

def check_job(meta,boards):
    if not isinstance(meta,dict) or set(meta)-{'traits'}!={'mode','quality','model'} or meta['mode']not in plan.LABELS or meta['quality']not in plan.QUALITY or meta['model']not in plan.MODELS:
        raise ValueError('bad_selection')
    plan.checked_traits(meta.get('traits',()))
    if len(boards)!=2 or any(len(b)>MAX_INPUT for b in boards):raise ValueError('invalid_input')
    if dimensions(boards[0])!=(1344,1344) or dimensions(boards[1])!=(1536,1024):
        raise ValueError('bad_boards')

def pack(meta,boards):
    check_job(meta,boards)
    return json.dumps(meta,separators=(',',':')).encode('ascii')+b'\n'+b''.join(struct.pack('!I',len(b))+b for b in boards)

def unpack(stream):
    meta=json.loads(stream.readline(513).decode('ascii'))
    boards=[]
    for i in range(2):
        n=struct.unpack('!I',stream.read(4))[0]
        if n>MAX_INPUT:raise ValueError('input_limit')
        blob=stream.read(n)
        if len(blob)!=n:raise ValueError('input_short')
        boards.append(blob)
    if stream.read(1):raise ValueError('input_bad')
    check_job(meta,boards)
    return meta,boards

def multipart(meta,boards):
    check_job(meta,boards)
    boundary=('----DawnInk'+secrets.token_hex(18)).encode('ascii')
    fields={'model':meta['model'],'prompt':plan.prompt(meta['mode'],meta.get('traits',())),
            'quality':meta['quality'],'size':plan.RESOLUTION,'n':'1','output_format':'png','background':'opaque'}
    body=[]
    for k,v in fields.items():
        body.extend([b'--'+boundary+b'\r\n',b'Content-Disposition: form-data; name="'+k.encode()+b'"\r\n\r\n',v.encode('utf8')+b'\r\n'])
    for filename,data in zip((b'reference.png',b'layout.png'),boards):
        body.extend([b'--'+boundary+b'\r\n',b'Content-Disposition: form-data; name="image[]"; filename="'+filename+b'"\r\n',
            b'Content-Type: image/png\r\n\r\n',data,b'\r\n'])
    body.append(b'--'+boundary+b'--\r\n')
    return 'multipart/form-data; boundary='+boundary.decode(),b''.join(body)

def call(meta,boards,key):
    if not key or not key.strip():return {'status':'no_key'},b''
    key=key.strip()
    if not key.isascii() or any(ord(c)<33 or ord(c)>126 for c in key):return {'status':'key_format'},b''
    content_type,raw=multipart(meta,boards)
    # HTTPSConnection neither follows redirects nor honors ambient HTTP proxies.
    # No automatic retry: a timed-out image edit may already have been billed.
    context=ssl.create_default_context()
    link=http.client.HTTPSConnection(ENDPOINT,timeout=300,context=context)
    try:
        link.request('POST',ROUTE,body=raw,headers={'Authorization':'Bearer '+key,
            'Content-Type':content_type,'Accept':'application/json','Connection':'close'})
        response=link.getresponse()
        if response.status!=200:
            return {'status':'http','code':int(response.status)},b''
        if response.getheader('Content-Type','').split(';')[0].strip().lower()!='application/json':
            return {'status':'format'},b''
        buf=response.read(MAX_REPLY+1)
        if len(buf)>MAX_REPLY:return {'status':'limit'},b''
        try:
            obj=json.loads(buf)
            entries=obj.get('data',[])
            if not isinstance(entries,list) or len(entries)!=1:return {'status':'format'},b''
            png=base64.b64decode(entries[0]['b64_json'],validate=True)
            w,h=dimensions(png)
            use=obj.get('usage')or {}
            tokens={k:use[k] for k in ('input_tokens','output_tokens','total_tokens')if type(use.get(k))is int and 0<=use[k]<100000000}
            return {'status':'ok','width':w,'height':h,'usage':tokens},png
        except Exception:return {'status':'format'},b''
    finally:link.close()

def run(inp,out):
    try:
        key=os.environ.pop('OPENAI_API_KEY','')
        meta,boards=unpack(inp)
        status,png=call(meta,boards,key)
    except ssl.SSLError:status,png={'status':'tls'},b''
    except (socket.timeout,TimeoutError):status,png={'status':'timeout'},b''
    except (http.client.HTTPException,ConnectionError,OSError):status,png={'status':'connection'},b''
    except Exception:status,png={'status':'protocol'},b''
    out.write(json.dumps(status,separators=(',',':')).encode('ascii')+b'\n'+png)
    out.flush()

if __name__=='__main__':
    run(sys.stdin.buffer,sys.stdout.buffer)
