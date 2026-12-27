import csv
import json
import platform
import time


def peak_bytes():
    if platform.system()=='Windows':
        import ctypes as c
        class Counters(c.Structure):
            _fields_=[('cb',c.c_uint32),('faults',c.c_uint32),('peak',c.c_size_t),
                      ('rest',c.c_size_t*7)]
        counts=Counters()
        counts.cb=c.sizeof(counts)
        if c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1),c.byref(counts),counts.cb):
            return counts.peak
        return None
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if platform.system()=='Darwin' else 1024)


def dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')


def export(root,events,summary,ev,started):
    events.sort(key=lambda e:e['video_timestamp'])
    from .axis import project,render
    for n,e in enumerate(events,1):
        e['event_id']=n
    project(root,events,summary)
    for name,blob in render(events,summary).items():
        (root/name).write_bytes(blob)
    dump(root/'events.json',events)
    summary.update(events=len(events),confirmed=sum(e['state']=='CAST_CONFIRMED' for e in events),
                   uncertain=sum(e['state']=='UNCERTAIN' for e in events),
                   cancelled=sum(e['state']=='CANCELLED' for e in events),
                   screenshots=len(ev.files),evidence_bytes=ev.used,skipped_images=ev.skipped,
                   peak_process_bytes=peak_bytes(),elapsed_seconds=round(time.perf_counter()-started,3),
                   score_type='heuristic',output_bytes=0)
    path=root/'summary.json'
    for _ in range(4):
        dump(path,summary)
        size=sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
        if size==summary['output_bytes']:
            break
        summary['output_bytes']=size
    return summary
