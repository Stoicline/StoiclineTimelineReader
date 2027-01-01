"""Clock validation. Visual similarity is never a probability."""
from bisect import bisect_right
from collections import deque
import json
from .evaluate import seconds


def valid(text):
    try:
        v=seconds(text)
        return v if v is not None and 0<=v<=300 else None
    except (TypeError,ValueError,AttributeError):
        return None


def options(f):
    candidates=[(f['clock'],f['clock_score'])]+list(f.get('clock_candidates',[]))
    return [(v,q,valid(v)) for v,q in candidates if valid(v) is not None]


def primary(frames,starts):
    previous=None
    buffer=deque()
    battle=None
    for f in frames:
        t=f['t']
        identity=bisect_right(starts,t)
        pause=f['scene']['pause']
        if identity!=battle or not f['visible'] or pause:
            while buffer:
                yield buffer.popleft()
            previous=None
        battle=identity
        candidates=options(f) if identity and f['visible'] and not pause else []
        if previous:
            dt=t-previous['t']
            last=seconds(previous['clock'])
            # MM:SS is a truncated interval. Do not reject a later decimal
            # observation just because it lies above that interval's floor.
            precision=.05 if '.' in previous['clock'] else .999
            candidates=[c for c in candidates if -precision<=last-c[2]<=4*dt+1.05]
        point=dict(t=t,clock=None,source='unknown',score=0.,rejected=bool(f['clock'] and not candidates))
        if identity and f['visible'] and not pause:
            point['_segment']=identity
            point['_support']=f.get('clock_support')
        if candidates:
            v,q,_=max(candidates,key=lambda c:('.' in c[0],c[1]))
            point.update(clock=v,source='observed',score=q)
            while buffer:
                middle=buffer.popleft()
                if previous and dt<=.65 and '.' in previous['clock'] and '.' in v:
                    value=last+(seconds(v)-last)*(middle['t']-previous['t'])/dt
                    m,s=divmod(round(value*1000),60000)
                    middle.update(clock=f'{m:02}:{s/1000:06.3f}',source='inferred')
                yield middle
            yield point
            previous=point
        else:
            buffer.append(point)
            while buffer and (t-buffer[0]['t']>.65 or len(buffer)>96):
                yield buffer.popleft()
    yield from buffer


def timeline(frames,starts):
    """Accept a secondary OCR digit sequence only with local temporal support."""
    pending=deque()
    past=deque(maxlen=32)

    def resolve():
        p=pending.popleft()
        hit=p.get('_support')
        if hit and (not p['clock'] or '.' not in p['clock']):
            v=valid(hit['text'])
            if v is not None:
                support=[]
                conflict=False
                decimal_witness=False
                for other in (*past,*pending):
                    dt=p['t']-other['t']
                    if not 0<abs(dt)<=.45:
                        continue
                    if dt>0 and other['source']=='observed' and '.' not in other['clock'] and abs(valid(other['clock'])-v)>3:
                        conflict=True
                    strong=other['source']=='observed' and '.' in other['clock']
                    text=other['clock'] if strong else (other.get('_support') or {}).get('text')
                    value=valid(text)
                    if value is None:
                        continue
                    delta=(value-v)*(1 if dt>0 else -1)
                    if -.035<=delta<=4*abs(dt)+.045:
                        support.append((dt,value))
                        decimal_witness|=strong
                    elif strong:
                        conflict=True
                coherent=(not conflict and len(support)>=3 and
                          max(x[1] for x in support)-min(x[1] for x in support)>.04)
                # A shifted box can turn MM:SS.mmm into SS:mm. Quarantine
                # a gross integer jump only with a separate consistent run.
                if coherent and decimal_witness and p['clock'] and abs(valid(p['clock'])-v)>3:
                    p.update(rejected=True,rejected_clock=p['clock'],clock=None)
                if coherent and (not p['clock'] or int(v)==valid(p['clock'])):
                    text=hit['text'][:5] if hit.get('seconds_only') else hit['text']
                    p.update(clock=text,source='observed',score=hit['score'],basis='temporal_glyphs')
        past.append(p)
        return {k:v for k,v in p.items() if not k.startswith('_')}

    last=None
    for p in primary(frames,starts):
        if last and (not p.get('_segment') or p.get('_segment')!=last.get('_segment')
                     or p['t']-last['t']>.5):
            while pending:
                yield resolve()
            past.clear()
        pending.append(p)
        last=p
        while len(pending)>32 or p['t']-pending[0]['t']>.45:
            yield resolve()
    while pending:
        yield resolve()


def apply_clock(root,stats,events,frames):
    pending=deque(sorted(events,key=lambda e:e['video_timestamp']))
    counts=dict(observed=0,inferred=0,unknown=0)
    rejected=0
    previous=None
    def apply(e,point):
        same=point and abs(point['t']-e['video_timestamp'])<1e-5
        nearby=point and abs(point['t']-e['video_timestamp'])<=.11 and point['clock']
        e['time_source']=point['source'] if same else 'inferred' if nearby else 'unknown'
        e['game_remaining_time']=point['clock'] if nearby else None
        e['game_time_score']=point['score'] if same else 0.
    with (root/'logs/clock.jsonl').open('w',encoding='utf8') as log:
        for point in timeline(frames,stats['battle_starts']):
            counts[point['source']]+=1
            rejected+=point['rejected']
            log.write(json.dumps(point)+'\n')
            while pending and pending[0]['video_timestamp']<=point['t']:
                e=pending.popleft()
                apply(e,min((p for p in (previous,point) if p),key=lambda p:abs(p['t']-e['video_timestamp'])))
            previous=point
    for e in pending:
        apply(e,previous)
    stats.update(clock_sources=counts,clock_rejected=rejected,
                 unknown_timer=stats['samples']-stats['hud_misses']-counts['observed'])
