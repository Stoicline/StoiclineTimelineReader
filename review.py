"""Local manual review for the frozen CLI. Standard library only."""
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import webbrowser
import revisions
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / 'manual-tests'
NAMES = dict(zip('ACHDSKG', '野外寿司 街区红寿司 室内主教 蓝黑白 野外大蛇 油桶蟹 Goz'.split()))
TOKEN = '/' + secrets.token_urlsafe(20) + '/'
job = dict(running=False)
lock = threading.Lock()


def folder(key):
    if key.startswith('native16-') and key[9:] in NAMES:
        return ROOT.parent / 'v16' / 'native16' / key[9:]
    if key in NAMES:
        return ROOT.parent / 'v15' / 'E' / key
    if not re.fullmatch(r'run-[0-9-]+', key):
        raise ValueError('找不到该记录')
    return DATA / key / 'result'


def read(p, default=None):
    return json.loads(p.read_text(encoding='utf8')) if p.is_file() else default


def source(key):
    if key.startswith('native16-') and key[9:] in NAMES:
        key=key[9:]
    if key not in NAMES:
        return Path(read(folder(key).parent / 'input.json')['video'])
    v = ROOT / 'validation'
    if key in 'SKG':
        samples = read(v / 'holdout-v14/samples.json', {})
        return Path(samples.get('C' if key == 'K' else key, {}).get('path',''))
    if key == 'A':
        matches = list((Path.home() / 'Downloads').glob('*野外寿司*mp4'))
        return matches[0] if len(matches)==1 else Path()
    sha = v / dict(C='generalization', H='holdout-v12', D='holdout-v13')[key] / 'input.sha256'
    return Path(sha.read_text().strip().split('  ',1)[1]) if sha.exists() else Path()


def catalog():
    records = {}
    for p in sorted(DATA.glob('run-*/result/summary.json'),reverse=True):
        k = p.parents[1].name
        records[k] = source(k).name + ' · ' + k[4:19]
    for k,name in NAMES.items():
        key='native16-'+k
        if (folder(key)/'decode.json').is_file():
            records[key]='V1.6 开发集 · '+name
    records.update({k:'V1.5 历史 · '+name for k,name in NAMES.items() if (folder(k)/'events.json').exists()})
    return records


window=None
active=None


def stop(closing=False):
    global shutdown
    with lock:
        if closing:
            shutdown=True
        if not job['running']:
            return False
        job.update(cancel=True,message='正在取消…')
        child=active
    if child and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    return True


shutdown=False


def clean_cache():
    """Only discard our own abandoned staging folders, never published records."""
    import shutil
    with lock:
        if job['running']:
            raise ValueError('分析结束后再清理缓存')
        count=0
        for p in DATA.glob('run-*/partial'):
            if (not p.is_symlink() and not p.parent.is_symlink() and
                re.fullmatch(r'run-[0-9-]+',p.parent.name)):
                shutil.rmtree(p)
                count+=1
        return f'已清理 {count} 个未完成的分析缓存，保留已完成记录及复核意见'


def analyze(path,key):
    global active
    dest=folder(key)
    staging=dest.parent/'partial'
    result=None
    try:
        dest.parent.mkdir(parents=True)
        (dest.parent/'input.json').write_text(json.dumps(dict(video=str(path))),encoding='utf8')
        cmd=([sys.executable,'--worker'] if getattr(sys,'frozen',False)
             else [sys.executable,'-B',str(ROOT/'desktop.py'),'--worker'])
        cmd+=['analyze',str(path),'--output',str(staging)]
        with (dest.parent/'analysis.log').open('w',encoding='utf8') as log:
            with lock:
                if job.get('cancel') or shutdown:
                    return
                active=subprocess.Popen(cmd,cwd=ROOT,stdin=(subprocess.DEVNULL if os.name=='nt' else subprocess.PIPE),stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE,text=True,encoding='utf8',errors='replace',
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            with active as process:
                last=''
                for line in process.stderr:
                    log.write(line)
                    last=line.strip()
                    if last.startswith('视频 ') and not job.get('cancel'):
                        job.update(message=last)
                if process.wait():
                    raise ValueError(last or '分析失败，请检查录像及格式')
        result='分析完成'
    except Exception as exc:
        result='分析失败：'+str(exc)
    finally:
        with lock:
            active=None
            done=None
            if job.get('cancel') or shutdown:
                result='分析已取消'
            elif result=='分析完成':
                try:
                    staging.rename(dest)
                    done=key
                except OSError as exc:
                    result='保存分析失败：'+str(exc)
            job.update(running=False,done=done,message=result)


def save_file(key,name,clip_id=None):
    import tempfile
    from feedback import bundle
    names={'axis.csv','axis.md','events.json','summary.json','original-events.json','feedback.zip'}
    if not window or name not in names or key not in catalog():
        raise ValueError('请选择有效记录')
    directory=(DATA.parent/'Exports' if os.name=='nt' else Path.home()/'Downloads'/'StoiclineTimelineReader')
    directory.mkdir(parents=True,exist_ok=True)
    tag=datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    path=directory/(tag+'-'+name)
    if path.exists():
        raise ValueError('导出文件名冲突，请重试')
    root=folder(key)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as fp:
        tmp=Path(fp.name)
    try:
        if name=='feedback.zip':
            bundle(root,DATA,key,source(key),tmp,clip_id)
        elif name=='original-events.json':
            tmp.write_bytes((root/'events.json').read_bytes())
        else:
            tmp.write_bytes(revisions.download(root,DATA,key,name))
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return '已导出 '+str(path)


def choose():
    if window:
        import webview
        picked=window.create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False)
        return picked[0] if picked else '' 
    if sys.platform=='darwin':
        cmd=['osascript','-e','POSIX path of (choose file with prompt "选择战斗录像")']
    elif os.name=='nt':
        cmd=['powershell','-NoProfile','-STA','-Command',
             '[Console]::OutputEncoding=[Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms; '
             '$p=New-Object Windows.Forms.OpenFileDialog; if ($p.ShowDialog() -eq "OK") {$p.FileName}']
    else:
        raise ValueError('请在输入框粘贴视频的本地完整路径')
    result=subprocess.run(cmd,capture_output=True,encoding='utf8')
    if result.returncode and '-128' not in result.stderr:
        raise ValueError('系统选取器不可用，请直接输入本地路径')
    return result.stdout.strip()


streams=set()
def cache_files():
    root=DATA.parent/'online-cache'
    if root.is_symlink():
        raise ValueError('缓存目录异常')
    return [p for p in root.glob('run-*/video.mp4') if not p.is_symlink() and not p.parent.is_symlink()
            and re.fullmatch('run-[0-9-]+',p.parent.name) and p.is_file()]

def import_video(body,key):
    import online,shutil
    directory=DATA.parent/'online-cache'/key
    created=False
    try:
        cache_files()
        directory.mkdir(parents=True)
        created=True
        path=online.download(body,directory,job)
    except Exception as exc:
        if created:shutil.rmtree(directory,ignore_errors=True)
        with lock:
            job.update(running=False,done=None,message='下载已取消' if job.get('cancel') else '下载失败，请检查公开权限、代理与磁盘空间。'+str(exc)[:160])
        return
    if job.get('cancel') or shutdown:
        shutil.rmtree(directory,ignore_errors=True)
        with lock:job.update(running=False,done=None,message='下载已取消')
        return
    job['message']='下载完成，正在分析'
    analyze(path,key)
    if body.get('auto') and job.get('done')==key:
        with lock:
            if not streams and path in cache_files():
                path.unlink(missing_ok=True)
                job['message']='分析完成，已移除缓存录像，仅保留结果与截图'


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,data,kind='application/json',code=200):
        if not isinstance(data,bytes):
            data=json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type',kind)
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def stream(self,p):
        size=p.stat().st_size
        header=self.headers.get('Range')
        match=re.fullmatch(r'bytes=(\d+)-(\d*)',header or '')
        start=int(match[1]) if match else 0
        end=min(size-1,int(match[2])) if match and match[2] else size-1
        if start>end:
            return self.send_error(416)
        self.send_response(206 if match else 200)
        self.send_header('Accept-Ranges','bytes')
        self.send_header('Content-Type',{'.mov':'video/quicktime','.webm':'video/webm','.mkv':'video/x-matroska'}.get(p.suffix.lower(),'video/mp4'))
        if match:
            self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length',str(end-start+1))
        self.end_headers()
        with p.open('rb') as fp:
            fp.seek(start)
            while fp.tell()<=end:
                data=fp.read(min(256*1024,end+1-fp.tell()))
                if not data:
                    break
                self.wfile.write(data)

    def do_GET(self):
        url=urlsplit(self.path).path
        host=f'127.0.0.1:{self.server.server_port}'
        if self.headers.get('Host')!=host or not url.startswith(TOKEN):
            return self.send_error(404)
        try:
            route=url[len(TOKEN):].split('/')
            if self.command=='POST':
                if self.headers.get('Origin')!='http://'+host or self.headers.get('Content-Type')!='application/json':
                    return self.send_error(403)
                n=int(self.headers['Content-Length'])
                if not 0<n<=32768:
                    return self.send_error(413)
                body=json.loads(self.rfile.read(n))
                if route==['preview']:
                    import online
                    return self.reply(online.preview(body))
                if route==['download']:
                    with lock:
                        if shutdown or job['running']:raise ValueError('已有任务')
                        key=datetime.now().strftime('run-%Y%m%d-%H%M%S-%f')
                        job.update(running=True,cancel=False,done=None,message='正在连接视频源')
                        threading.Thread(target=import_video,args=(body,key),daemon=True).start()
                    return self.reply(key)
                if route==['cache']:
                    with lock:
                        files=cache_files()
                        if body.get('clear'):
                            if streams or job['running']:raise ValueError('请等待播放器或任务释放文件后重试')
                            for file in files:file.unlink(missing_ok=True)
                            files=[]
                        return self.reply(sum(p.stat().st_size for p in files))
                if route==['cancel']:
                    return self.reply(stop())
                if route==['clean']:
                    return self.reply(clean_cache())
                if route==['save']:
                    return self.reply(save_file(body['key'],body['name'],body.get('clip_id')))
                if route==['choose']:
                    return self.reply(choose())
                if route==['start']:
                    path=Path(body['video'].strip().strip('"').strip("'")).expanduser()
                    if not path.is_absolute() or not path.is_file() or path.suffix.lower() not in {'.mp4','.mov','.mkv','.webm','.m4v','.avi'}:
                        raise ValueError('请选择存在的本地视频文件，或粘贴完整路径')
                    with lock:
                        if shutdown or job['running']:
                            raise ValueError('已有分析任务正在运行')
                        key=datetime.now().strftime('run-%Y%m%d-%H%M%S-%f')
                        job.update(running=True,cancel=False,done=None,message='准备读取视频…')
                        threading.Thread(target=analyze,args=(path,key)).start()
                    return self.reply(key)
                if route==['edit']:
                    key=body['key']
                    if key not in catalog():
                        raise ValueError('记录不存在')
                    with lock:
                        result=revisions.view(folder(key),DATA,key,body)
                    return self.reply(dict(result,video=source(key).is_file()))
                if route==['note']:
                    key=body['key']
                    if key not in catalog():
                        raise ValueError('记录不存在')
                    with lock:
                        p=DATA/'notes'/(key+'.json')
                        p.parent.mkdir(parents=True,exist_ok=True)
                        notes=read(p,{})
                        notes[str(int(body['id']))]=dict(result=body['result'],text=body['text'])
                        tmp=p.with_suffix('.tmp')
                        tmp.write_text(json.dumps(notes,ensure_ascii=False,indent=2),encoding='utf8')
                        tmp.replace(p)
                    return self.reply(True)
                return self.send_error(404)
            if route==['']:
                return self.reply((ROOT/'ui/review.html').read_bytes(),'text/html; charset=utf-8')
            if route==['status']:
                return self.reply(dict(job,records=catalog(),desktop=window is not None))
            if len(route)<2 or route[1] not in catalog():
                return self.send_error(404)
            action,key=route[:2]
            dest=folder(key)
            if action=='result':
                return self.reply(dict(revisions.view(dest,DATA,key),video=source(key).is_file()))
            if action=='video':
                with lock:streams.add(self)
                try:return self.stream(source(key))
                finally:
                    with lock:streams.discard(self)
            if action=='image' and re.fullmatch(r'[0-9.]+\.jpg',route[2]):
                return self.reply((dest/'evidence'/route[2]).read_bytes(),'image/jpeg')
            if action=='original' and route[2]=='events.json':
                return self.reply((dest/'events.json').read_bytes(),'application/octet-stream')
            if action=='file' and route[2] in ('axis.csv','axis.md','events.json','summary.json'):
                return self.reply(revisions.download(dest,DATA,key,route[2]),'application/octet-stream')
            self.send_error(404)
        except (BrokenPipeError,ConnectionResetError):
            pass
        except Exception as exc:
            self.reply(str(exc),code=400)

    do_POST=do_GET


if __name__=='__main__':
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        url=f'http://127.0.0.1:{server.server_port}'+TOKEN
        print('Stoic TLReader 本地复核 · 按 Ctrl+C 关闭服务\n'+url,flush=True)
        if '--no-browser' not in sys.argv:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
