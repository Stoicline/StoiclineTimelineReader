"""Streaming replay over the completed observation log. No image history."""
from bisect import bisect_right
from collections import deque
import json
from .segments import segment
from .lifecycle import Hand
from .state_machine import Machine


def rows(root):
    with (root/'logs/trace.jsonl').open(encoding='utf8') as fp:
        yield from map(json.loads,fp)


def replay(root,stats,preview,window,drop,hz):
    starts=segment(root,stats,[])
    images={(e['video_timestamp'],e['skill_slot']):e['screenshot_paths'] for e in preview}
    machine=Machine(window,drop,defer=True)
    hand=Hand()
    candidates=[]
    last=None
    gap=False
    current=0
    pauses=[]
    paused=None
    def collect(batch):
        for e in batch:
            e.update(battle_id=current,screenshot_paths=images.get((e['video_timestamp'],e['skill_slot']),[]))
            candidates.append(e)
    for f in rows(root):
        t=f['t']
        if f['scene']['pause']:
            if paused is None:
                paused=t
        elif paused is not None:
            pauses.append([paused,t])
            paused=None
        if not f['visible']:
            if last and not gap:
                collect(machine.interrupt(last))
                gap=True
                hand=Hand()
            continue
        identity=bisect_right(starts,t)
        if last and (identity!=current or (not gap and t-last['t']>max(.9,2.1/hz))):
            if not gap:
                collect(machine.interrupt(last))
            hand=Hand()
        elif gap and last['cost'] is not None and f['cost'] is not None and last['cost']-f['cost']>=drop:
            machine.add(f,'gap_cost_change',before=last['cost'])
        current=identity
        gap=False
        if not f['regions']['cards']['located']:
            f['selected']=machine.selected
        hand.update(f)
        badges=f.get('markers',([(0,0)]*3,False))[0]
        f['card_digits']=[0 if z>.86 else None for z,_ in badges]
        collect(machine.step(f))
        last=f
    if last and not gap:
        collect(machine.interrupt(last))
    if paused is not None:
        pauses.append([paused,t])
    stats['pause_candidates']=pauses
    from .operation import resolve_exits
    resolve_exits(rows(root),candidates)
    with (root/'logs/candidates.json').open('w',encoding='utf8') as fp:
        json.dump(candidates,fp,ensure_ascii=False)
    return candidates


def finalize(root,stats,events):
    starts=stats['battle_starts']
    for e in events:
        t=e['video_timestamp']
        e['battle_id']=bisect_right(starts,t)
        e['time_source']='observed' if e['game_remaining_time'] else 'unknown'
        e['activation_timestamp']=t if e['state']=='CAST_CONFIRMED' else None
        e.setdefault('selection_timestamp',None)
        e.setdefault('cost_change_timestamp',t if 'native_pts' in e['detection_evidence'] else None)
        e.setdefault('animation_timestamp',None)
    from .chronology import apply_clock
    apply_clock(root,stats,events,rows(root))
    stats['preview_stages']=stats.pop('stages')
    stats['stages']=[dict(t=t,kind='battle_start',battle_id=i+1) for i,t in enumerate(starts)]
    conflicts=0
    transitions=0
    for row in rows(root):
        conflicts+=int(bool((row.get('cost_observation') or {}).get('conflict')))
        transitions+=len(row.get('rotations',[]))
    stats.update(meter_conflicts=conflicts,rotations=transitions)
    faults=[]
    n=stats['samples']-stats['hud_misses']
    if conflicts>max(5,n*.2):
        faults.append('meter_conflicts')
    if transitions>max(8,3*sum(e['state']=='CAST_CONFIRMED' for e in events)):
        faults.append('unexplained_rotations')
    if not n:
        faults.append('no_hud')
    elif stats['unknown_timer']>.8*n:
        faults.append('timer_unavailable')
    if n and stats['unknown_cost']>.5*n:
        faults.append('cost_unavailable')
    if len(stats['unobservable'])>max(5,n*.04):
        faults.append('frequent_hud_loss')
    if any(not b['confirmed'] for b in stats['boundary_evidence']):
        faults.append('ambiguous_boundary')
    if n>100 and not any(e['state']=='CAST_CONFIRMED' for e in events):
        faults.append('sparse_events')
    if sum(e['state']=='UNCERTAIN' for e in events)>max(3,len(events)//3):
        faults.append('unresolved_evidence')
    stats['diagnostics']=faults
    stats['analysis_status']=('unreliable' if not n or 'sparse_events' in faults else
        'partial' if any(x.endswith('unavailable') for x in faults) else
        'review' if faults or any(e['state']=='UNCERTAIN' for e in events) else 'complete')


def align(root,stats,events,path,ev,drop):
    """Only move a paused rotation if an actual debit follows it."""
    from .video import Video
    from .hud import normalize,crop
    from . import signed,regions
    history=deque(maxlen=128)
    pending=deque(sorted(events,key=lambda e:e['video_timestamp']))
    def resolve(e):
        t=e['video_timestamp']
        slot=e['skill_slot']
        nearby=[f for f in history if -.95<=f['t']-t<=.9 and
                bisect_right(stats['battle_starts'],f['t'])==e['battle_id']]
        corroborate(e,nearby)
        if e['detection_evidence']==['rotation']:
            from .operation import assess_rotation
            for sample in nearby:
                if sample['t']==t:
                    assess_rotation(e,sample.get('lettering',{}).get(str(slot)))
                    break
        if e.get('cost_before')==10 and 'native_pts' not in e['detection_evidence']:
            for sample in nearby:
                if sample['t']==e.get('cost_before_timestamp'):
                    e['rail_before']=(sample.get('cost_observation') or {}).get('extension')
                    break
        picks=[f['t'] for f in nearby if slot and f.get('selected')==slot and f['t']<=t]
        if picks and 'strip_rebound' not in e['detection_evidence']:
            e['selection_timestamp']=picks[-1]
        if 'drop' not in e['detection_evidence'] or 'native_pts' in e['detection_evidence'] or 'strip_rebound' in e['detection_evidence']:
            return
        debit=next((f for f in nearby if f['t']>=t and f['cost'] is not None
                    and e['cost_before']-f['cost']>=drop and abs(e['cost_after']-f['cost'])<.26),None)
        if not debit:
            return
        u=debit['t']
        e['cost_change_timestamp']=u
        if u-t<.15 or not any(t<=f['t']<u and f['scene']['pause'] for f in nearby):
            return
        exact=u
        rect=debit['boxes']['cost']
        if debit['source']=='raid':
            with Video(path) as v:
                low=None
                for pts,frame in v.frames(max(t,u-.2),u+.15,hz=None):
                    a=normalize(frame)
                    ev.push(pts,a)
                    bar=crop(a,rect)
                    if regions.track(bar)<.8:
                        continue
                    val=signed.read(bar,None,(debit.get('cost_observation') or {}).get('width_ratio',1))['bar']
                    if val is not None and abs(val-e['cost_after'])<.35:
                        if low is not None:
                            exact=low
                            break
                        low=pts
                    else:
                        low=None
                e['screenshot_paths']=ev.save(exact) or e['screenshot_paths']
        e.update(video_timestamp=exact,cost_change_timestamp=exact,
                 game_remaining_time=debit['clock'] if exact==u else None,
                 game_time_score=debit['clock_score'] if exact==u else 0.)
        e['detection_evidence'].append('debit_after_panel')
    for f in rows(root):
        history.append(f)
        while pending and f['t']-pending[0]['video_timestamp']>=.9:
            resolve(pending.popleft())
    for e in pending:
        resolve(e)


def corroborate(e,nearby):
    """A hidden rotation needs targeting, a slot transition and separate meter evidence."""
    slot=e['skill_slot']
    if not slot or e['state']!='UNCERTAIN' or not {'selection_end','drop','persistent'}<=set(e['detection_evidence']):
        return
    t=e['video_timestamp']
    live=[f for f in nearby if f['visible'] and not f['scene']['pause'] and f['cost'] is not None]
    active=[f for f in live if abs(t-f['t'])<.32 and f.get('selected')==slot]
    if len(active)<2 or not any((f['changes'][slot-1] or 0)>.7 for f in live if abs(t-f['t'])<.14):
        return
    post=[f for f in live if 0<=f['t']-t<=.45 and abs(f['cost']-e['cost_after'])<.4]
    if len(post)<2 or any(f['cost']>=e['cost_before']-.3 for f in live if 0<f['t']-t<=.45):
        return
    # Independent badge on both sides, or sustained change of rail polarity.
    def badge(f):
        reading=f.get('cost_observation') or {}
        return reading.get('number') if not reading.get('conflict') else None
    before=[f for f in live if 0<t-f['t']<.24]
    if not before:
        return
    signed=before[-1]['cost']>=0 and all(f['cost']<0 and
        (f.get('cost_observation') or {}).get('fill')=='orange' for f in post)
    digit=badge(before[-1])
    replaced=digit is not None and sum(badge(f) is not None and badge(f)<digit for f in post)>=2 and any(
        f['t']>active[-1]['t'] and f['cards'][slot-1]=='transition' for f in post)
    if signed or replaced:
        e.update(state='CAST_CONFIRMED',review_required=False,event_type='paid_cast',confidence_score=.78)
        e['detection_evidence'].extend(['targeting_sequence','slot_transition',
            'sustained_polarity_change' if signed else 'digit_debit_and_exit'])
