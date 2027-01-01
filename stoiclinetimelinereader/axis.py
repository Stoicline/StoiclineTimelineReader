"""Shared projection for the CLI and human review. Never edits the observation log."""
import csv
import io
import json
from bisect import bisect_right
from collections import deque
from statistics import median
from .evaluate import seconds


def order(e):
    clock=seconds(e.get('game_remaining_time'))
    return e['battle_id'], -(clock if clock is not None else -1), e['video_timestamp']


def stamp(value):
    m,s=divmod(round(value*1000),60000)
    return f'{m:02}:{s/1000:06.3f}'


def cost(e,local,overlap=False):
    if e.get('rail_before'):
        from .signed import calibrate_pair
        calibrate_pair(e,e['rail_before'])
    before,after=e.get('cost_before'),e.get('cost_after')
    net=round(before-after,4) if before is not None and after is not None else None
    signals=e.get('detection_evidence',[])
    original=e.get('initial_prediction',e)
    same_slot=original.get('skill_slot')==e.get('skill_slot')
    e.update(observed_net_drop=net,shared_debit=overlap,
             displayed_skill_cost=0 if same_slot and 'zero_badge' in signals else None)
    if e.get('cost_source')=='manually_corrected':
        return
    e.update(estimated_actual_cost=None,cost_source='unknown',cost_confidence=None)
    if e['state']!='CAST_CONFIRMED' or net is None or overlap:
        return
    if same_slot and 'zero_badge' in signals and 'banner_onset' in signals and abs(net)<.58:
        e.update(estimated_actual_cost=0,cost_source='zero_sequence',cost_confidence=.72)
        return
    if net<=0 or 'persistent' not in signals or 'gap_cost_change' in signals:
        return
    t=e.get('cost_change_timestamp') or e['video_timestamp']
    prev=e.get('cost_before_timestamp')
    pre=[(u,c) for u,c,bad in local if t-.65<=u<t and c is not None and not bad]
    if prev is None and pre and abs(pre[-1][1]-before)<.18:
        prev=pre[-1][0]
    if prev is None or not 0<t-prev<=.19:
        return
    if any(bad for u,c,bad in local if prev-.045<=u<=t+.04):
        return
    post=[c for u,c,bad in local if t<=u<t+.17 and not bad and c is not None]
    if any(c>after+.55 for c in post):
        return
    # Use local PTS slopes only when the rail is stable and below its cap.
    rates=[(b-a)/(v-u) for u,a in pre for v,b in pre if .19<v-u<.6 and b<9.98]
    rate=median(rates) if rates else None
    if rate is not None and 0<=rate<=2 and max(rates)-min(rates)<.85:
        e.update(estimated_actual_cost=round(net+rate*(t-prev),3),
                 cost_source='meter_local_regen',cost_confidence=.8)
    elif t-prev<=.115:
        e.update(estimated_actual_cost=net,cost_source='meter_short_interval',cost_confidence=.56)
    if e.get('extended_rail') and e['estimated_actual_cost'] is not None:
        e['cost_source']='extended_'+e['cost_source']


def interpolate(t,anchors):
    left=[a for a in anchors if a[0]<=t]
    right=[a for a in anchors if a[0]>=t]
    if not left or not right:
        return None
    u,a=max(left)
    v,b=min(right)
    if u==v:
        return stamp(a) if a==b else None
    if v-u>2 or not 0<=a-b<=4*(v-u)+.05:
        return None
    return stamp(a+(b-a)*(t-u)/(v-u))


def second_edges(observed):
    """Bracket an integer transition only across consecutive, nearby OCR points."""
    for (t,a),(u,b) in zip(observed,observed[1:]):
        if 0<u-t<=.215 and int(a)-int(b)==1:
            yield (t+u)/2,float(int(a))


def project(root,events,stats,*,clock_path=None):
    """Window of compact observations. A pause, HUD gap or reset breaks a clock segment."""
    trace=root/'logs/trace.jsonl'
    clocks=clock_path or root/'logs/clock.jsonl'
    starts=stats.get('battle_starts',[])
    ordered=sorted(events,key=lambda e:e['video_timestamp'])
    pending=deque(ordered)
    manual=[(e['battle_id'],e['video_timestamp'],seconds(e['game_remaining_time'])) for e in ordered
            if e.get('time_source')=='manually_corrected' and e.get('game_remaining_time')]
    geometry=deque(maxlen=30)
    prices=deque(maxlen=360)
    previous={}
    history=deque(maxlen=360)
    def resolve(e):
        t=e['video_timestamp']
        battle=e['battle_id']
        local=[r for r in history if abs(r[0]-t)<=2.1 and r[1]==battle]
        if {'zero_badge','banner_onset'}<=set(e.get('detection_evidence',[])):
            # The banner often appears a frame after the selected event.
            # Require the immediately preceding sample and the activation
            # sample itself. Never turn a gap or a pause into a zero drop.
            pair=[(u,c,bad) for u,_,c,bad,_,_ in local if 0<=t-u<=.19][-2:]
            e.update(cost_before=None,cost_after=None,cost_before_timestamp=None,cost_after_timestamp=None)
            if pair and abs(pair[-1][0]-t)<1.e-5 and not pair[-1][2]:
                e.update(cost_after=pair[-1][1],cost_after_timestamp=t)
                if len(pair)==2 and pair[0][0]<t and not pair[0][2]:
                    e.update(cost_before=pair[0][1],cost_before_timestamp=pair[0][0])
        prev=e.get('cost_before_timestamp')
        debit=e.get('cost_change_timestamp') or t
        shared=prev is not None and any(
            prev<(other.get('cost_change_timestamp') or other['video_timestamp'])<=debit
            for other in ordered if other is not e and other['battle_id']==battle
            and other['state']=='CAST_CONFIRMED'
            and ('drop' in other['detection_evidence'] or other.get('reviewed'))
            and not (other.get('cost_source')=='manually_corrected' and other.get('estimated_actual_cost')==0))
        cost(e,[(u,c,bad) for u,_,c,bad,_,_ in local],shared)
        from .prices import before
        from .rail_slots import consensus
        e['rail_capacity']=consensus(geometry,t,battle)
        e['rail_capacity_source']='inferred' if e['rail_capacity'] is not None else 'unknown'
        slot=e.get('skill_slot')
        pair=battle,slot
        price=before(prices,t,battle,slot,previous.get(pair,-1))
        if price is not None and e.get('displayed_skill_cost') is None:
            e['displayed_skill_cost']=price
        if e['state']=='CAST_CONFIRMED':
            previous[pair]=t
        if e.get('manual_clock') or e.get('time_source')=='manually_corrected' or not local:
            return
        if e.get('observed_clock'):
            e.update(game_remaining_time=e['observed_clock'],time_source='observed',
                     game_time_score=e.get('observed_clock_score'))
        e.pop('inference_method',None)
        if e.get('time_source')=='observed' and '.' in (e.get('game_remaining_time') or ''):
            return
        def clear(u):
            return not any(stop for v,_,_,_,stop,_ in local if min(t,u)-1e-6<=v<=max(t,u)+1e-6)
        edits=[(u,a) for b,u,a in manual if b==battle and abs(t-u)<=2 and clear(u)]
        anchors=[(u,seconds(v)) for u,_,_,_,stop,v in local if v and '.' in v and not stop and
                 not any(abs(u-x)<.06 for x,_ in edits) and clear(u)]
        val=interpolate(t,anchors+edits)
        method='decimal_anchors'
        if not val:
            seen=[(u,seconds(v)) for u,_,_,_,stop,v in local if v and not stop and clear(u)]
            edges=[(u,a) for u,a in second_edges(seen) if not any(abs(u-x)<.11 for x,_ in edits)]
            if edges:
                val=interpolate(t,edges+edits)
                method='second_transitions'
        if e.get('time_source')=='observed':
            original=e.get('game_remaining_time')
            if not val or int(seconds(val))!=int(seconds(original)):
                return
            e.update(observed_clock=original,observed_clock_score=e.get('game_time_score'))
        if val:
            e['inference_method']=method
        nearest=min(local,key=lambda row:abs(row[0]-t))
        if val or edits or not clear(nearest[0]) or abs(nearest[0]-t)>.11:
            e.update(game_remaining_time=val,time_source='inferred' if val else 'unknown',game_time_score=0.)
    if trace.exists() and clocks.exists():
        last=None
        with trace.open(encoding='utf8') as fp,clocks.open(encoding='utf8') as cp:
            for f,q in zip(map(json.loads,fp),map(json.loads,cp)):
                u=f['t']
                if (clock_path is not None or 't' in q) and abs(q['t']-u)>1e-5:
                    raise ValueError('时间观测与视频采样点不一致')
                stop=not f['visible'] or f['scene']['pause'] or (last is not None and u-last>.5)
                bad=stop or bool((f.get('cost_observation') or {}).get('conflict'))
                if f.get('rail_geometry') and not stop:
                    geometry.append((u,bisect_right(starts,u),f['rail_geometry']['capacity']))
                prices.append((u,bisect_right(starts,u),f.get('prices',[None]*3),
                               [1,2,3] if stop else (f.get('rotations') or [])+(f.get('refills') or [])))
                history.append((u,bisect_right(starts,u),f['cost'],bad,stop,
                                q['clock'] if q['source']=='observed' else None))
                last=u
                while pending and pending[0]['video_timestamp']<=u-2.1:
                    resolve(pending.popleft())
    for e in pending:
        resolve(e)
    for e in events:
        human=e.get('cost_source')=='manually_corrected'
        e['skill_cost']=e.get('estimated_actual_cost') if human else e.get('displayed_skill_cost')
        e['skill_cost_source']='manual' if human else 'badge' if e['skill_cost'] is not None else 'unknown'
        e['cost_review_required']=e['skill_cost'] is None
        raw=e.get('game_remaining_time')
        e['axis_time']=(e.get('observed_clock') or raw.split('.')[0]) if raw and e.get('time_source')=='inferred' else raw
        e['axis_time_source']='observed' if e.get('observed_clock') and e.get('time_source')=='inferred' else e.get('time_source')
    return sorted(events,key=order)


FIELDS=('battle_id game_remaining_time time_source skill_slot estimated_actual_cost observed_net_drop '
        'cost_before cost_after displayed_skill_cost cost_source cost_confidence video_timestamp '
        'event_id state event_type review_required notes estimated_skill_cost character_id target '
        'confidence_score detection_evidence screenshot_paths selection_timestamp activation_timestamp '
        'cost_before_timestamp cost_after_timestamp cost_change_timestamp animation_timestamp game_time_score observed_clock observed_clock_score inference_method').split()


FIELDS = ['battle_id','axis_time','axis_time_source','skill_slot','skill_cost','skill_cost_source',
          'cost_review_required','rail_capacity'] + [k for k in FIELDS if k not in ('battle_id','skill_slot')]

def render(events,summary):
    buf=io.StringIO(newline='')
    writer=csv.writer(buf)
    writer.writerow(FIELDS)
    md=['# Stoic TLReader · 技能轴','',summary.get('analysis_status','unknown')+' '+' '.join(summary.get('diagnostics',[])),
        '未知时间列在本场末尾。评分为启发式。净下降为前后观测差，估算扣费另列。','']
    if not summary.get('observable',True):
        md.append('**全段不可观测，无法判断技能释放。**')
    if summary.get('unobservable'):
        md.append('不可观测区间（视频秒） '+str(summary['unobservable']))
    md+=['','|场次|游戏剩余|来源|槽位|技能费用（卡面或人工）|净下降|前→后|标价|状态|视频秒|备注|证据|',
         '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for e in sorted(events,key=order):
        def val(k):
            return str(e[k]) if e.get(k) is not None else '?'
        row=[json.dumps(e[k],ensure_ascii=False) if isinstance(e.get(k),list) else e.get(k) for k in FIELDS]
        note=e.get('notes','')
        if note.lstrip().startswith(('=','+','-','@')):
            row[FIELDS.index('notes')]="'"+note
        writer.writerow(row)
        links=' '.join(f'[{i}]({p})' for i,p in enumerate(e.get('screenshot_paths',[]),1))
        md.append('|'.join(['',*[val(k) for k in ('battle_id','axis_time','axis_time_source','skill_slot','skill_cost','observed_net_drop')],val('cost_before')+'→'+val('cost_after'),
                            val('displayed_skill_cost'),val('state'),val('video_timestamp'),
                            note.replace('|','／').replace('\n',' '),links,'']))
    return {'axis.csv':buf.getvalue().encode('utf-8-sig'),'axis.md':('\n'.join(md)+'\n').encode()}
