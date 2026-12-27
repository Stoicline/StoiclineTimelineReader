"""Compare frozen worker and local CLI, cancel, then exercise invalid input."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import review
from tests.fixture import make

exe=Path(sys.argv[1]).resolve(strict=True)
subprocess.run([str(exe),'--check-online'],timeout=60,check=True)
print('Frozen yt-dlp extractors ready',flush=True)
with tempfile.TemporaryDirectory(dir=root) as d:
    base=Path(d)
    movie=base/'中文 含空格'/('A'*78)/('B'*74)/'样本 视频.mp4'
    movie.parent.mkdir(parents=True)
    make(movie,6)
    invalid=base/'无效 录像.mp4'
    invalid.write_bytes(b'invalid')
    review.DATA=base/'records'
    def analyze(video,key,cancel=False):
        review.job.update(running=True,cancel=False)
        with patch.object(sys,'executable',str(exe)),patch.object(sys,'frozen',True,create=True):
            th=threading.Thread(target=review.analyze,args=(video,key))
            th.start()
            if cancel:
                until=time.monotonic()+20
                while review.active is None and time.monotonic()<until and th.is_alive():
                    time.sleep(.05)
                assert review.active
                child=review.active
                assert review.stop()
                assert child.wait(timeout=5) is not None
            
            th.join(60 if video == invalid else 300)

            if th.is_alive() or review.active is not None:
                child = review.active

                print(
                    f'SMOKE TIMEOUT: {key}, '
                    f'thread_alive={th.is_alive()}, '
                    f'child_pid={child.pid if child else None}',
                    flush=True
                )

                review.stop()
                th.join(15)

                log = review.folder(key).parent / 'analysis.log'

                if log.exists():
                    print(
                        log.read_text(
                            encoding='utf8',
                            errors='replace'
                        )[-4000:],
                        flush=True
                    )

                raise AssertionError(
                    f'Worker did not exit: {key}'
                )

            assert not th.is_alive()
            assert review.active is None

        print(key,review.job['message'][:32],flush=True)
        return review.folder(key)
    bad=analyze(invalid,'run-1')
    assert not bad.exists() and '失败' in review.job['message']
    stop=analyze(movie,'run-2',True)
    assert not stop.exists() and '取消' in review.job['message']
    good=analyze(movie,'run-3')
    assert good.exists(),(good.parent/'analysis.log').read_text(encoding='utf8')[-600:]
    print(review.clean_cache())
    assert good.exists() and not (stop.parent/'partial').exists()
    def compare(video,packaged):
        original=packaged.parent/'source'
        subprocess.run([sys.executable,'-B','-m','stoiclinetimelinereader.cli','analyze',str(video),'--output',
                        str(original)],check=True,cwd=root,stdout=subprocess.DEVNULL)
        a,b=[json.loads((p/'events.json').read_text(encoding='utf8')) for p in (original,packaged)]
        assert a==b and len(a)>0
        summary=json.loads((packaged/"summary.json").read_text(encoding="utf8"))
        print("frozen analysis seconds, worker peak bytes",summary["elapsed_seconds"],summary["peak_process_bytes"])
        print('identical events',len(a),'path length',len(str(video)),flush=True)
    compare(movie,good)
    if len(sys.argv)>2:
        video=Path(sys.argv[2]).resolve(strict=True)
        compare(video,analyze(video,'run-4'))
