"""StoiclineTimelineReader V1.6 Beta 1 desktop entry. The HTTP API never leaves loopback."""
import os
import sys
import threading
from pathlib import Path


def worker():
    # Windows windowed applications have no Python standard streams by default.
    stdin,stderr=0,2
    if os.name=='nt' and getattr(sys,'frozen',False):
        import ctypes,msvcrt
        std=ctypes.WinDLL('kernel32').GetStdHandle
        std.restype=ctypes.c_void_p
        stdin=msvcrt.open_osfhandle(std(-10),os.O_RDONLY|os.O_BINARY)
        stderr=msvcrt.open_osfhandle(std(-12),os.O_WRONLY|os.O_BINARY)
    sys.stderr=os.fdopen(stderr,'w',encoding='utf8',buffering=1,closefd=False)
    sys.stdout=open(os.devnull,'w')
    def watch_parent():
        try:
            os.read(stdin,1)
        finally:
            os._exit(130)
    threading.Thread(target=watch_parent,daemon=True).start()
    from stoiclinetimelinereader.cli import main
    sys.argv.pop(1)
    return main()


def acquire(directory):
    directory.mkdir(parents=True,exist_ok=True)
    guard=(directory/'instance.lock').open('a+b')
    try:
        if os.name=='nt':
            import msvcrt
            guard.seek(0)
            msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return guard
    except OSError:
        guard.close()
        return None


def run():
    import time
    start=time.monotonic()
    import review,webview
    from feedback import VERSION
    if sys.platform=='darwin':
        base=Path.home()/'Library/Application Support'
    else:
        base=Path(os.environ['LOCALAPPDATA'])
        if base.drive.upper()=='C:':
            import ctypes
            buf=ctypes.create_unicode_buffer(32768)
            if ctypes.windll.shell32.SHGetFolderPathW(None,16,None,0,buf)==0:
                base=Path(buf.value)/'StoiclineTimelineReaderData'
    store=base/'StoiclineTimelineReader'
    # Reuse existing Beta 1 records without moving user data.
    legacy=base/'StoicAxis'
    if base.name=='StoiclineTimelineReaderData':
        legacy=base.parent/'StoicAxisData'/'StoicAxis'
    if not store.exists() and (legacy/'records').is_dir():
        store=legacy
    guard=acquire(store)
    if not guard:
        return
    review.DATA=store/'records'
    review.NAMES.clear()
    review.DATA.mkdir(exist_ok=True)
    cache=store/'cache'
    cache.mkdir(exist_ok=True)
    with guard,review.ThreadingHTTPServer(('127.0.0.1',0),review.Handler) as server:
        port=server.server_port
        url=f'http://127.0.0.1:{port}'+review.TOKEN
        window=webview.create_window(VERSION,url,width=1200,height=820,min_size=(850,600))
        review.window=window
        def on_loaded():
            (store/'startup.log').write_text(f'{VERSION} port={port} loaded={time.monotonic()-start:.3f}s\n',encoding='utf8')
        window.events.loaded+=on_loaded
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            webview.start(private_mode=True,storage_path=str(cache),debug=False,
                          gui='edgechromium' if os.name=='nt' else 'cocoa')
        finally:
            review.stop(closing=True)
            server.shutdown()
            thread.join()


if __name__=='__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    if sys.argv[1:2]==['--worker']:
        sys.exit(worker())
    run()
