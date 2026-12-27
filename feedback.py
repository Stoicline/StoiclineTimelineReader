"""Local, opt-in feedback. Never archive a directory or free text."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from tempfile import TemporaryDirectory
import json
import platform
import re

VERSION='Stoic TLReader V1.6 Beta 1'
EVENT_FIELDS=set(('skill_cost skill_cost_source cost_review_required rail_capacity axis_time axis_time_source event_id battle_id video_timestamp skill_slot state event_type timestamp_source game_remaining_time '
    'time_source cost_before cost_after observed_net_drop estimated_actual_cost estimated_skill_cost '
    'displayed_skill_cost cost_source cost_confidence review_required reviewed confidence_score '
    'game_time_score operation_state review_reason detection_evidence shared_debit').split())


def clean(event):
    out={}
    for k,v in event.items():
        if k not in EVENT_FIELDS and not k.endswith('_timestamp'):
            continue
        if k=='detection_evidence':
            out[k]=[s for s in v if re.fullmatch('[a-zA-Z0-9_]+',s)]
        elif v is None or isinstance(v,(int,float)) or (isinstance(v,str) and
                re.fullmatch(r'[a-zA-Z0-9_.:-]+',v)):
            out[k]=v
    return out


def clip(video,t,output):
    import av
    from stoiclinetimelinereader.video import Video
    start=max(0,t-2)
    count=0
    with Video(video) as v, av.open(str(output),'w',format='mp4') as mux:
        stream=mux.add_stream('mpeg4',rate=30)
        stream.codec_context.pix_fmt='yuv420p'
        for pts,img in v.frames(start,t+2,hz=30):
            if not count:
                stream.codec_context.width=img.shape[1]//2*2
                stream.codec_context.height=img.shape[0]//2*2
            frame=av.VideoFrame.from_ndarray(img,format='bgr24')
            frame.pts=round((pts-start)*30)
            if count and frame.pts<=previous:
                continue
            previous=frame.pts
            for pkt in stream.encode(frame):
                mux.mux(pkt)
            count+=1
        if not count:
            raise ValueError('所选事件附近没有视频帧')
        for pkt in stream.encode():
            mux.mux(pkt)
    return dict(start=start,event_pts=t,frames=count,audio=False)


def bundle(root,data,key,video,destination,clip_id=None):
    import revisions
    import cv2 as cv
    import numpy as np
    cv.setNumThreads(1)
    info=revisions.view(root,data,key)
    store=revisions.document(data/'reviews'/(key+'.json'),dict(version=0,changes=[]))
    if store['version']!=info['version']:
        raise ValueError('复核记录已更新，请重新导出')
    raw=revisions.document(root/'events.json')
    stats=revisions.document(root/'summary.json')
    current={e['event_id']:e for e in info['events']}
    original={e['event_id']:e for e in raw}
    actions=[]
    for c in store['changes']:
        n=c['id']
        op='delete' if c.get('delete') else 'add' if 'event_id' in c['patch'] else 'edit'
        actions.append(dict(id=n,operation=op,patch=clean(c.get('patch',{}))))
    perf={k:stats[k] for k in ('elapsed_seconds','peak_process_bytes','samples','battles',
        'hud_rate','timer_rate','cost_rate','screenshots','output_bytes','review_count') if k in stats}
    meta=dict(version=VERSION,schema=1,system=platform.system(),architecture=platform.machine(),
              video={k:stats['video'].get(k) for k in ('width','height','average_fps','codec','duration')},
              performance=perf,review_version=info['version'],independent_labels=False,
              reviewed_ids=sorted(n for n,e in current.items() if e.get('reviewed')),
              removed_ids=sorted(original.keys()-current.keys()),clip=None)
    # Only validated numeric progress records. Paths and exceptions never leave the device.
    log=root.parent/'analysis.log'
    progress=[]
    if log.is_file():
        with log.open(errors='replace',encoding='utf8') as f:
            for line in f:
                m=re.fullmatch(r'视频 ([0-9.]+) / ([0-9.?]+) 秒 · 事件 ([0-9]+)',line.strip())
                if m:
                    progress.append(m.groups())
    with ZipFile(destination,'w',ZIP_DEFLATED) as z:
        def write(name,value):
            z.writestr(name,json.dumps(value,ensure_ascii=False,allow_nan=False,indent=2))
        write('predictions.json',[clean(e) for e in raw])
        write('changes.json',actions)
        write('reviewed.json',[clean(e) for e in current.values()])
        write('progress.json',progress)
        evidence={}
        priorities=sorted(raw,key=lambda e:e['event_id'] in current and not current[e['event_id']].get('reviewed'))
        for e in priorities:
            n=e['event_id']
            if n in current and not current[n].get('reviewed') and not e.get('review_required'):
                continue
            paths=e.get('screenshot_paths',[])
            if not paths or len(evidence)>=32:
                continue
            rel=paths[len(paths)//2]
            if not re.fullmatch(r'evidence/[0-9.]+\.jpg',rel) or not (root/rel).is_file():
                continue
            img=cv.imdecode(np.frombuffer((root/rel).read_bytes(),np.uint8),cv.IMREAD_COLOR)
            if img is not None:
                h,w=img.shape[:2]
                dest=f'evidence/{n}.jpg'
                z.writestr(dest,cv.imencode('.jpg',img[int(.74*h):,int(.57*w):])[1].tobytes())
                evidence[n]=dest
        meta['hud_crops']=evidence
        if clip_id is not None:
            if clip_id not in current or not video.is_file():
                raise ValueError('无法取得选中事件的原片')
            with TemporaryDirectory(dir=destination.parent) as tmp:
                movie=Path(tmp)/'clip.mp4'
                meta['clip']=clip(video,current[clip_id]['video_timestamp'],movie)
                meta['clip']['event_id']=clip_id
                z.write(movie,'clip.mp4')
        write('manifest.json',meta)
