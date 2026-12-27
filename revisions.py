"""Review changes are independent of predictions, raw logs and evaluation labels."""
from collections import Counter
import json
import math
import hashlib
import re
from pathlib import Path
from stoiclinetimelinereader.axis import project,render,stamp
from stoiclinetimelinereader.evaluate import seconds

STATES={'CAST_CONFIRMED':'manual_cast','CANCELLED':'cancelled','UNCERTAIN':'uncertain_activation','REJECTED':'false_positive'}


def document(path,default=None):
    return json.loads(path.read_text(encoding='utf8')) if path.is_file() else default


def number(v,limit):
    if v in (None,''):
        return None
    n=float(v)
    if not math.isfinite(n) or not 0<=n<=limit:
        raise ValueError('数字超出有效范围')
    return n


def change(body,events,stats,last_id=0):
    eid=body.get('id')
    new=eid is None
    if new:
        eid=max(last_id,max(events,default=0))+1
        t=number(body.get('video_timestamp'),stats['video']['duration'] or 86400)
        if t is None:
            raise ValueError('请填写视频秒数')
        b=int(body['battle_id'])
        if not 1<=b<=max(1,stats['battles']):
            raise ValueError('场次无效')
        e=dict(event_id=eid,battle_id=b,video_timestamp=t,time_source='unknown',game_remaining_time=None,
               skill_slot=None,cost_before=None,cost_after=None,estimated_actual_cost=None,displayed_skill_cost=None,
               detection_evidence=['manual_add'],screenshot_paths=[],state='UNCERTAIN',event_type='uncertain_activation')
    else:
        if eid not in events:
            raise ValueError('事件不存在')
        if body.get('delete'):
            return {'id':eid,'delete':True}
        e=events[eid]
    slot=body.get('skill_slot')
    state=body.get('state')
    if slot not in (None,1,2,3) or state not in STATES:
        raise ValueError('槽位或状态无效')
    patch=dict(skill_slot=slot,state=state,review_required=state=='UNCERTAIN',
               notes=str(body.get('notes',''))[:1500],reviewed=True)
    if state!=e['state'] or new:
        patch.update(event_type=STATES[state],activation_timestamp=e['video_timestamp'] if state=='CAST_CONFIRMED' else None,
                     confidence_score=None,operation_state='MANUAL')
    if not new and 'video_timestamp' in body:
        t=number(body['video_timestamp'],stats['video']['duration'] or 86400)
        if t is None:
            raise ValueError('请填写视频秒数')
        if t!=e['video_timestamp']:
            patch.update(video_timestamp=t,activation_timestamp=t if state=='CAST_CONFIRMED' else None,
                         timestamp_source='manually_corrected',observed_clock=None,
                         game_time_score=None,inference_method=None)
            if not e.get('manual_clock'):
                patch.update(time_source='unknown',game_remaining_time=None)
    if state in ('REJECTED','CANCELLED'):
        patch.update(estimated_actual_cost=None,cost_source='unknown',cost_confidence=None)
    elif 'actual' in body:
        patch.update(estimated_actual_cost=number(body['actual'],100),cost_source='manually_corrected',cost_confidence=None)
    if 'clock' in body:
        clock=body['clock'] or None
        if clock and (not re.fullmatch(r'\d{1,2}:[0-5]\d(?:\.\d{1,3})?',clock) or seconds(clock)>300):
            raise ValueError('游戏时间应为分:秒，可带 1–3 位小数，最大 05:00')
        patch.update(game_remaining_time=stamp(seconds(clock)) if clock else None,
                     time_source='manually_corrected' if clock else 'unknown',manual_clock=True,game_time_score=None,inference_method=None)
    return {'id':eid,'patch':{**e,**patch} if new else patch}


def view(root,data,key,body=None):
    if body is None:
        return _view(root,data,key)
    # Multiple review servers may be open during a local upgrade. Serialise
    # their read-check-replace cycle, then reject an outdated client version.
    folder=data/'reviews'
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/(key+'.lock')).open('a+b') as guard:
        import os
        if os.name=='nt':
            import msvcrt
            guard.seek(0)
            msvcrt.locking(guard.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(guard,fcntl.LOCK_EX)
        return _view(root,data,key,body)


def _view(root,data,key,body=None):
    stats=document(root/'summary.json')
    original=document(root/'events.json')
    legacy=document(data/'notes'/(key+'.json'),{})
    path=data/'reviews'/(key+'.json')
    store=document(path,dict(version=0,changes=[]))
    events={e['event_id']:e.copy() for e in original}
    # Optional later observations are bound to the exact prediction bytes.
    # No inference from filenames, labels or human edit history.
    extra=root.parent.parent/'rail-study'
    digest=hashlib.sha256((root/'events.json').read_bytes()).hexdigest()
    study=root.parent.parent/'clock-study'/digest
    clock_path=None
    if (study/'observations.json').is_file() and (study/'logs/clock.jsonl').is_file():
        clock_path=study/'logs/clock.jsonl'
        for eid,reading in document(study/'observations.json').items():
            e=events[int(eid)]
            if reading['video_timestamp']!=e['video_timestamp']:
                raise ValueError('倒计时补测与原预测不一致')
            e.update({k:reading[k] for k in ('time_source','game_remaining_time','game_time_score')})
            for k in ('observed_clock','observed_clock_score','inference_method'):
                e.pop(k,None)
    if extra.is_dir():
        for eid,reading in document(extra/(digest+'.json'),{}).items():
            if reading and int(eid) in events:
                events[int(eid)]['rail_before']=reading
    operations=root.parent.parent/'operation-study'/(digest+'.json')
    for eid,patch in document(operations,{}).items():
        events[int(eid)].update(patch)
    for e in events.values():
        if e['state']=='CANCELLED' and 'retained_card_no_debit' in e['detection_evidence']:
            e['review_required']=False
    for n,note in legacy.items():
        if int(n) in events:
            events[int(n)].update(notes=note.get('text',''),legacy_review=note.get('result'))
    def apply(c):
        i=c['id']
        if c.get('delete'):
            del events[i]
        else:
            events.setdefault(i,{}).update(c['patch'])
    if body is not None:
        if body.get('version')!=store['version']:
            raise ValueError('复核记录已更新，请先刷新页面')
        if body.get('undo'):
            if not store['changes']:
                raise ValueError('没有可撤销的记录')
            store['changes'].pop()
    for c in store['changes']:
        apply(c)
    selected=None
    if body is not None:
        if not body.get('undo'):
            c=change(body,events,stats,store.get('last_id',0))
            store['last_id']=max(c['id'],store.get('last_id',0))
            apply(c)
            selected=c['id']
            store['changes'].append(c)
        store['version']+=1
    updated=bool(clock_path or operations.is_file())
    for raw in original:
        e=events.get(raw['event_id'])
        if e is None:
            continue
        if e.get('reviewed') or updated:
            e['initial_prediction']={field:raw.get(field) for field in (
                'state','skill_slot','video_timestamp','game_remaining_time','time_source','estimated_actual_cost','event_type')}
    result=project(root,list(events.values()),stats,clock_path=clock_path)
    for e in result:
        if e.get('reviewed') and (e.get('cost_source')=='manually_corrected' or e['state']!='CAST_CONFIRMED'):
            e['estimated_skill_cost']=e.get('estimated_actual_cost')
    if body is not None:
        tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps(store,ensure_ascii=False,allow_nan=False),encoding='utf8')
        tmp.replace(path)
    return dict(events=result,version=store['version'],canUndo=bool(store['changes']),selected=selected,
                battles=stats['battles'],folder=str(root),diagnostics=stats.get('diagnostics',[]),
                notes=legacy,duration=stats['video']['duration'])


def download(root,data,key,name):
    info=view(root,data,key)
    events=info['events']
    summary=document(root/'summary.json')
    axis=[e for e in events if e['state']=='CAST_CONFIRMED']
    # clock_sources and timer_rate refer to sampled frames, never to axis entries.
    summary.update(axis_clock_sources=Counter(e.get('time_source') or 'unknown' for e in axis),
                   axis_cost_sources=Counter(e.get('cost_source') or 'unknown' for e in axis))
    summary.update(review_version=info['version'],events=len(events),review_count=sum(e['review_required'] for e in events),
                   confirmed=sum(e['state']=='CAST_CONFIRMED' for e in events),
                   cancelled=sum(e['state']=='CANCELLED' for e in events),
                   uncertain=sum(e['state']=='UNCERTAIN' for e in events),
                   rejected=sum(e['state']=='REJECTED' for e in events))
    if name in ('events.json','summary.json'):
        return json.dumps(events if name=='events.json' else summary,ensure_ascii=False,indent=2).encode()
    # The playable axis excludes rejected detections and cancellations.
    return render(axis,summary)[name]
