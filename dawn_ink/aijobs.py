# SPDX-License-Identifier: GPL-3.0-or-later
"""One-shot isolated HTTPS request with explicit in-session consent."""
from pathlib import Path
import os,subprocess,sys,tempfile,time,json
from . import aiworker

MESSAGE={
    'no_key':'当前 Blender 进程没有 OPENAI_API_KEY，请从已注入变量的环境重启 Blender。',
    'key_format':'环境变量格式异常，请检查是否包含空格或换行。',
    'timeout':'请求超时，服务器可能已处理。请先确认用量，再决定是否重试。',
    'connection':'未收到服务器响应。请检查连接和用量，插件不会自动重试。',
    'tls':'TLS 证书验证失败，连接已停止。',
    'limit':'返回内容超出大小上限。',
    'format':'未收到可用的 PNG 画稿，请核对模型权限和服务状态。',
    'protocol':'请求或返回格式校验失败。',
    'stopped':'已停止本地等待。服务器可能已开始处理，请查看用量。'}
CODES={400:'参数或输入图被拒绝，请核对模型、尺寸与内容。',401:'未通过身份验证，请检查本机 API 密钥。',403:'项目或组织无权限，请核对图片模型访问权限。',404:'当前项目未找到该模型或接口。',408:'服务超时，请先查看用量。',413:'提交的图片过大。',429:'达到限额或可用额度不足，请先检查 OpenAI 项目用量。'}

def describe(result):
    if result.get('status')=='http':
        code=int(result.get('code',0))
        return 'OpenAI HTTP %d · '%code+CODES.get(code,'服务未成功返回图片，不会自动重试。')
    return MESSAGE.get(result.get('status'),'图片请求未完成。')

def available():
    return bool(os.environ.get('OPENAI_API_KEY','').strip())

def interpreter():
    ver=f'{sys.version_info.major}.{sys.version_info.minor}'
    root=Path(sys.prefix)/'bin'
    choices=['python.exe'] if os.name=='nt' else ['python'+ver,'python3']
    for exe in choices:
        p=root/exe
        if p.is_file():return str(p)
    raise ValueError('找不到当前 Blender 随附的 Python 解释器。仍可导入本地图集。')

def start(meta,boards):
    if not available():raise ValueError(MESSAGE['no_key'])
    cmd=[interpreter(),'-I','-B','-S','-X','utf8',str(Path(__file__).resolve().with_name('aiworker.py'))]
    block=aiworker.pack(meta,boards)
    req=tempfile.TemporaryFile(mode='w+b')
    reply=tempfile.TemporaryFile(mode='w+b')
    try:
        req.write(block);req.flush();req.seek(0)
        # Only the user's inherited environment can supply the credential.
        env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','TEMP','TMP','TMPDIR','LANG','WINDIR','OPENAI_API_KEY'}}
        p=subprocess.Popen(cmd,stdin=req,stdout=reply,stderr=subprocess.DEVNULL,
            shell=False,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return {'proc':p,'reply':reply,'start':time.monotonic()}
    except Exception:
        reply.close()
        raise RuntimeError('未能启动独立的请求进程。')from None
    finally:req.close()

def stop(job):
    p=job['proc']
    try:
        if p.poll() is None:
            p.terminate()
            try:p.wait(timeout=1.5)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=1.)
    except (OSError,subprocess.SubprocessError):pass
    job['reply'].close()

def collect(job):
    proc=job['proc']
    if proc.poll() is None:
        if time.monotonic()-job['start']<340:return None
        stop(job);return {'status':'timeout'},b''
    try:
        with job['reply'] as stream:
            if proc.returncode!=0:raise ValueError()
            stream.seek(0)
            r=json.loads(stream.readline(900))
            if r.get('status')!='ok':return r,b''
            raw=stream.read(aiworker.MAX_PNG+1)
            aiworker.dimensions(raw)
            return r,raw
    except Exception:return {'status':'protocol'},b''
