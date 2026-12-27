"""Explicit online imports. Never accept a destination from the browser."""
import ipaddress
import re
import shutil
import socket
from pathlib import Path
from urllib.parse import urlsplit

def normalize(url):
    url=url.strip()
    if re.fullmatch(r'BV[0-9A-Za-z]{10}',url):
        return 'https://www.bilibili.com/video/'+url
    if url.startswith(('b23.tv/','www.bilibili.com/')):
        url='https://'+url
    u=urlsplit(url)
    if u.scheme not in ('https','http') or not u.hostname or u.username or u.password:
        raise ValueError('请输入 BV 号、B站链接或公开 MP4 地址')
    if u.hostname in ('b23.tv','bilibili.com','www.bilibili.com','m.bilibili.com'):
        if u.hostname=='b23.tv' or u.path.startswith('/video/'):
            return url
    if not u.path.lower().endswith('.mp4'):
        raise ValueError('仅支持公开 MP4 或 B站视频')
    for addr in socket.getaddrinfo(u.hostname,u.port or 443):
        if not ipaddress.ip_address(addr[4][0]).is_global:
            raise ValueError('仅接受公网视频地址')
    return url

def options(body):
    proxy=body.get('proxy','').strip()
    if proxy and urlsplit(proxy).scheme not in ('http','https','socks5'):
        raise ValueError('代理应为 HTTP、HTTPS 或 SOCKS5 地址')
    return dict(quiet=True,no_warnings=True,noplaylist=True,cachedir=False,
                retries=1,socket_timeout=12,proxy=proxy,fixup='never',
                noprogress=True,allowed_extractors=['BiliBili','Generic'])

def preview(body):
    import yt_dlp
    url=normalize(body['url'])
    with yt_dlp.YoutubeDL(options(body)) as y:
        info=y.extract_info(url,download=False)
    if info.get('availability') in ('premium_only','subscriber_only','needs_auth','private'):
        raise ValueError('仅支持公开可访问的视频')
    formats=[]
    for f in info.get('formats') or [info]:
        if f.get('vcodec')=='none' or f.get('ext')!='mp4' or f.get('has_drm'):continue
        code=str(f.get('format_id',''))
        if not re.fullmatch(r'[\w.-]+',code):continue
        h=f.get('height') or 0
        size=f.get('filesize') or f.get('filesize_approx')
        label=(str(h)+'p' if h else '原画')+(' · 无声' if f.get('acodec')=='none' else '')
        if size:label+=f' · 约 {size/1048576:.1f} MiB'
        formats.append((abs(h-720),code,label))
    if not formats:raise ValueError('没有可直接下载的公开 MP4 视频流')
    return dict(title=info.get('title'),duration=info.get('duration'),formats=sorted(formats))

def download(body,folder,job):
    import yt_dlp
    code=body['format']
    if not re.fullmatch(r'[\w.-]+',code):raise ValueError('请选择清晰度')
    if job.get('cancel'):raise InterruptedError('已取消')
    path=folder/'video.mp4'
    def progress(d):
        if job.get('cancel'):raise InterruptedError('已取消')
        n=d.get('downloaded_bytes',0)
        total=d.get('total_bytes') or d.get('total_bytes_estimate')
        if shutil.disk_usage(folder).free<150*1024**2:raise OSError('磁盘空间不足')
        job['message']=f'下载 {n/1048576:.1f} MiB'+(f' · {100*n/total:.1f}%' if total else '')
    opts=options(body)
    opts.update(format=code,outtmpl=str(path),progress_hooks=[progress],overwrites=False)
    with yt_dlp.YoutubeDL(opts) as y:
        y.extract_info(normalize(body['url']),download=True)
    if job.get('cancel') or not path.is_file():raise ValueError('下载未完成')
    return path
