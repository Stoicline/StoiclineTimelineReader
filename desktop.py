"""StoiclineTimelineReader V1.6 Beta 1 desktop entry. The HTTP API never leaves loopback."""
import os
import sys
import threading
from pathlib import Path



def watch_parent():
    if os.name == 'nt':
        # Avoid a blocking CRT read on fd 0 while native extensions load.
        import _winapi
        parent = _winapi.OpenProcess(0x00100000, False, os.getppid())  # SYNCHRONIZE
        try:
            _winapi.WaitForSingleObject(parent, _winapi.INFINITE)
        finally:
            _winapi.CloseHandle(parent)
    else:
        os.read(0, 1)


def worker():
    if sys.stderr is None and os.name == 'nt':
        # Windowed PyInstaller leaves Python streams unset. Own only a duplicate.
        import _winapi
        import msvcrt
        handle = _winapi.GetStdHandle(-12)
        proc = _winapi.GetCurrentProcess()
        copy = _winapi.DuplicateHandle(proc, handle, proc, 0, False, 2)
        fd = msvcrt.open_osfhandle(copy, os.O_WRONLY | os.O_BINARY)
        sys.stderr = os.fdopen(fd, 'w', encoding='utf8', buffering=1)
    elif sys.stderr is None:
        sys.stderr = os.fdopen(2, 'w', encoding='utf8', buffering=1, closefd=False)
    else:
        sys.stderr.reconfigure(encoding='utf8', errors='replace', line_buffering=True)

    def monitor():
        try:
            watch_parent()
        finally:
            os._exit(130)

    threading.Thread(target=monitor, daemon=True).start()
    from stoiclinetimelinereader.cli import main
    sys.argv.pop(1)
    with open(os.devnull, 'w') as sink:
        from contextlib import redirect_stdout
        with redirect_stdout(sink):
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
    if sys.argv[1:2]==['--check-online']:
        import online, yt_dlp
        with yt_dlp.YoutubeDL(online.options({})) as downloader:
            if not {'BiliBili','Generic'} <= set(downloader._ies):
                sys.exit(1)
        sys.exit(0)
    if sys.argv[1:2]==['--worker']:
        sys.exit(worker())
    run()
