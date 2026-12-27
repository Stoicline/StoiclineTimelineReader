"""Bounded native-PTS confirmation of short debit sequences."""
import cv2 as cv
from .video import Video
from .hud import normalize,crop
from . import regions,raid,signed
from .cards import Cards
from .geometry import local_box,inside


def inspect(video,start,end,threshold,ev,context=None):
    cards=Cards()
    prior=rect=None
    last=-1.
    ratio=1.
    drops=[]
    rotations=[]
    from .operation import hand_sample,target
    samples=[]
    if context is not None:
        context.update(frames=[],costs=[],rotations=rotations,drops=[])
    states=[]
    count=0
    # Bounded 30fps evidence budget, independent of the default scan rate.
    from collections import deque
    ev.frames=deque(maxlen=72)
    for t,frame in video.frames(start,end,hz=None):
        count+=1
        a=normalize(frame)
        ev.push(t,a)
        if rect is None or t-last>.3:
            hit=regions.find_meter(a)
            if not hit:
                rect=None
                prior=None
                continue
            _,rect,k=hit
            last=t
            hand=local_box(rect[:2],(16,-81,244,-1),k)
            ratio=max(1.,signed.span(crop(a,rect)) or 1.)
        if not inside(hand):
            continue
        raw,changes,slot=cards.raid(crop(a,hand),t)
        samples.append(hand_sample(t,crop(a,hand)))
        if context is not None:
            panel=cv.resize(cv.cvtColor(crop(a,hand),cv.COLOR_BGR2GRAY),(228,80))
            context['frames'].append((t,samples[-1][1],panel))
        states.append((t,raw))
        rotations.extend((t,i) for i in changes)
        bar=crop(a,rect)
        number,_=signed.number(a,rect)
        value=signed.read(bar,number,ratio)['bar']
        if value is None or regions.track(bar)<.8:
            continue
        if context is not None:
            context['costs'].append((t,value))
        if drops and t-drops[-1]['video_timestamp']<=.45 and value<=drops[-1]['cost_before']-threshold*.65:
            drops[-1]['persistent']=True
        if prior and t-prior[0]<.11 and prior[1]-value>=threshold:
            anchor=regions.find_timer(a)
            clock,q=raid.clock(crop(a,anchor[1])) if anchor else (None,0.)
            drops.append(dict(video_timestamp=t,cost_before_timestamp=prior[0],cost_before=prior[1],cost_after=value,
                              estimated_skill_cost=round(prior[1]-value,2),game_remaining_time=clock,
                              game_time_score=q,skill_slot=slot,rail_before=prior[2]))
        prior=t,value,signed.extended(a,rect) if value==10 and ratio==1 else None
    if context is not None:
        context['drops']=[e['video_timestamp'] for e in drops]
    found=[]
    from .association import assign,rotation_score
    sustained=[e for e in drops if e.pop('persistent',False)]
    def compatible(e,r):
        return rotation_score(e,r) if -.04<=r[0]-e['video_timestamp']<=.46 else 0
    for e,hit in assign(sustained,rotations,compatible):
        e.update(skill_slot=hit[1],state='CAST_CONFIRMED',event_type='paid_cast',
                     character_id=None,target=None,confidence_score=.87,review_required=False,
                     detection_evidence=['native_pts','drop','persistent','rotation'])
        found.append(e)
    # A displaced overlay may hide the EMPTY glyph. Only use an isolated
    # targeted transition within a separately corroborated burst.
    if len(found)>=2 and len(sustained)==len(found)+1:
        missing=[e for e in sustained if e not in found][0]
        t=missing['video_timestamp']
        slots=[i+1 for i in range(3) if any(abs(u-t)<.05 and a[i]=='transition' for u,a in states)
               and sum(0<u-t<.18 and a[i]=='obscured' for u,a in states)>=2
               and any(.18<u-t<.45 and a[i]=='normal' for u,a in states)
               and not any(s==i+1 and abs(u-t)<.46 for u,s in rotations)]
        if len(slots)==1 and missing['skill_slot'] in (None,slots[0]):
            missing.update(skill_slot=slots[0],state='CAST_CONFIRMED',event_type='paid_cast',
                           character_id=None,target=None,confidence_score=.76,review_required=False,
                           detection_evidence=['native_pts','drop','persistent','transition_overlay_return'])
            found=sorted(found+[missing],key=lambda e:e['video_timestamp'])
    used=set()
    for e in sustained:
        t=e['video_timestamp']
        hint=target(samples,t)
        if not hint or hint[:2] in used or any(abs(d['video_timestamp']-t)<.32 for d in sustained if d is not e):
            continue
        slot,press,exit_time,reason=hint
        used.add(hint[:2])
        if e in found:
            if reason!='target_strip':
                continue
            if e['skill_slot']!=slot:
                e['rotation_slot']=e['skill_slot']
                e['skill_slot']=slot
                e['detection_evidence'].remove('rotation')
                e['detection_evidence'].append('rotation_conflict')
        else:
            e.update(skill_slot=slot,state='CAST_CONFIRMED',event_type='paid_cast',
                     character_id=None,target=None,confidence_score=.8,review_required=False,
                     detection_evidence=['native_pts','drop','persistent'])
            found.append(e)
        # A strip may linger after payment. Preserve the last visual cue
        # without presenting a later frame as the initial selection.
        seen=[u for u,s,_,_ in samples if -.25<=u-t<=0 and s[slot-1] and sum(s)==1]
        visible_press=seen[-1] if seen else press if press<=t else None
        e.update(selection_timestamp=visible_press,last_target_timestamp=press,card_change_timestamp=exit_time)
        e['detection_evidence'].extend([reason,'icon_exit'])
    return count,sorted(found,key=lambda e:e['video_timestamp'])


def fuse(events,found,record,ev):
    """Only reconcile one-to-one, sustained debits. Keep both readings for audit."""
    links=[]
    for hit in found:
        for e in events:
            if not {'drop','persistent'}<=set(e['detection_evidence']):
                continue
            if abs(e['video_timestamp']-hit['video_timestamp'])<=.12:
                links.append((e,hit))
    for e,hit in links:
        log=dict(original=e.copy(),native=hit.copy())
        record.setdefault('fusion',[]).append(log)
        if sum(a is e or b is hit for a,b in links)!=1:
            log['decision']='ambiguous'
            continue
        if abs(e['estimated_skill_cost']-hit['estimated_skill_cost'])>.45:
            log['decision']='fee_conflict'
            continue
        slot=hit['skill_slot']
        if e['skill_slot'] not in (None,slot) and 'rotation_conflict' not in hit['detection_evidence'] and (
                'rotation' in e['detection_evidence'] or
                ('selection_end' in e['detection_evidence'] and e['state']=='UNCERTAIN')):
            log['decision']='rotation_conflict'
            continue
        log['decision']='native'
        e.update(hit,screenshot_paths=ev.save(hit['video_timestamp']) or e.get('screenshot_paths',[]))
        e['detection_evidence']=hit['detection_evidence']+['native_fusion']
        # Consume the matching isolated rotation, never another debit.
        rotations=[r for r in events if r['state']=='UNCERTAIN' and r['skill_slot']==slot
                   and 'rotation' in r['detection_evidence'] and 'drop' not in r['detection_evidence']
                   and -.04<=r['video_timestamp']-hit['video_timestamp']<=.46]
        if len(rotations)==1:
            log['absorbed']=rotations[0]
            events.remove(rotations[0])


def triggers(rows):
    """Use edges, not every frame of an occlusion or prolonged animation."""
    previous=None
    stable=0
    lost=None
    hidden=None
    multi=False
    for f in rows:
        t=f['t']
        live=f['visible']
        value=f['cost'] if live else None
        changed=sum(s in ('transition','empty') for s in f['cards'])>=2
        if previous and previous['visible'] and not live:
            hidden=t
            yield t-.32,t+.8,'hud_loss'
        if live and hidden is not None:
            if t-hidden>=.8:
                yield t-.72,t+.56,'hud_return'
            hidden=None
        if stable>=2 and value is None and previous['cost'] is not None:
            lost=(t,previous['cost'])
            yield t-.3,t+.8,'meter_loss'
        if lost and value is not None:
            at,c=lost
            if t-at<2.5 and (c-value>.6 or changed or f['rotations']):
                yield at-.3,t+.55,'recovery'
            lost=None
        if live and changed and not multi and (f['rotations'] or f.get('selected') or
                f.get('cost_state')=='drop' or sum((x or 0)>.65 for x in f['changes'])>=2 and value is not None):
            yield t-.32,t+.65,'multi_slot'
        multi=changed
        stable=stable+1 if value is not None else 0
        previous=f


def merge(requests,start,end):
    windows=[]
    for l,r,reason in sorted(requests,key=lambda w:w[0]):
        l,r=max(l,start),min(r,end)
        if l>=r:
            continue
        if windows and l<=windows[-1][1] and r-windows[-1][0]<=5:
            windows[-1][1]=max(windows[-1][1],r)
            windows[-1][2].append(reason)
        else:
            windows.append([l,r,[reason]])
    return windows


def reconcile_run(events,found,record,ev,starts):
    """Require monotone, balanced cost steps for replacing an entire burst."""
    from bisect import bisect_right
    if len(found)<2:
        return False
    times=[e['video_timestamp'] for e in found]
    if any(b-a>.55 for a,b in zip(times,times[1:])):
        return False
    if any(abs(a['cost_after']-b['cost_before'])>.5 for a,b in zip(found,found[1:])):
        return False
    battle=bisect_right(starts,times[0])
    if not battle or battle!=bisect_right(starts,times[-1]):
        return False
    nearby=[e for e in events if times[0]-.14<=e['video_timestamp']<=times[-1]+.46
            and e['battle_id']==battle and e['state']!='CANCELLED']
    paid=[e for e in nearby if 'drop' in e['detection_evidence']]
    if any(e['state']=='CAST_CONFIRMED' and e not in paid for e in nearby):
        return False
    if len(paid)==1 and len(found)>1 and all('rotation' in e['detection_evidence'] for e in found):
        # One coarse sample may span two or more distinct sustained debits.
        first,last=found[0],found[-1]
        if (abs(paid[0]['cost_before']-first['cost_before'])>.35 or
                abs(paid[0]['cost_after']-last['cost_after'])>.35):
            return False
    elif paid and (len(paid)!=len(found) or any(
        abs(a['estimated_skill_cost']-b['estimated_skill_cost'])>.46 or
        abs(a['video_timestamp']-b['video_timestamp'])>.42
        for a,b in zip(sorted(paid,key=lambda e:e['video_timestamp']),found))):
        return False
    if not paid and ('recovery' not in record['reasons'] or any(
            'rotation' not in e['detection_evidence'] for e in found)):
        return False
    replaced=paid+[e for e in nearby if e not in paid and ('gap_cost_change' in e['detection_evidence']
             or ('rotation' in e['detection_evidence'] and any(e['skill_slot']==n['skill_slot']
             and -.04<=e['video_timestamp']-n['video_timestamp']<=.46 for n in found)))]
    record.update(original=replaced,decision='balanced_native_run')
    for e in replaced:
        events.remove(e)
    for e in found:
        e.update(battle_id=battle,screenshot_paths=ev.save(e['video_timestamp']))
        events.append(e)
    return True


def refine(path,events,ev,start,end,drop):
    from .offline import rows
    from .segments import boundaries
    starts,_=boundaries(rows(ev.root))
    ordered=sorted(events,key=lambda e:e['video_timestamp'])
    from . import rebound
    requests=list(triggers(rows(ev.root)))
    triples=list(rebound.candidates(ordered))
    for first,_,tail in triples:
        requests.append((first['video_timestamp']-.32,tail['video_timestamp']+.71,'rebound'))
    for i,e in enumerate(ordered):
        t=e['video_timestamp']
        if 'gap_cost_change' in e['detection_evidence']:
            requests.append((t-1.7,t+.42,e))
        elif i and t-ordered[i-1]['video_timestamp']<.55 and e['battle_id']==ordered[i-1]['battle_id']:
            requests.append((ordered[i-1]['video_timestamp']-.24,t+.76,'adjacent'))
        if 'drop' in e['detection_evidence'] and e.get('estimated_skill_cost',0)>=1.3 and any(
                a is not e and abs(t-a['video_timestamp'])<.55 and 'rotation' in a['detection_evidence']
                and 'drop' not in a['detection_evidence'] for a in ordered[max(0,i-3):i+4]):
            requests.append((t-.4,t+.85,'extra_rotation'))
        if e['state']=='UNCERTAIN' and 'persistent' in e['detection_evidence']:
            requests.append((t-.28,t+.72,'unresolved'))
    report=[]
    windows=merge(requests,start,end)
    if windows:
        with Video(path) as v:
            for left,right,items in windows:
                needs_switch=any(left<=e['video_timestamp']<right and e.get('operation_state')=='SWITCHED'
                                 for e in ordered)
                check_rebound='rebound' in items
                context={} if needs_switch or check_rebound else None
                n,found=inspect(v,left,right,drop,ev,context) if context is not None else inspect(v,left,right,drop,ev)
                gaps=[e for e in items if isinstance(e,dict)]
                reasons=sorted(set(i for i in items if isinstance(i,str)))
                record=dict(start=left,end=right,frames=n,reasons=reasons,native=[e.copy() for e in found],
                            debits=[(e['video_timestamp'],e['skill_slot']) for e in found],split=False)
                report.append(record)
                if not gaps:
                    if not reconcile_run(events,found,record,ev,starts):
                        fuse(events,found,record,ev)
                        recover_interrupted(events,found,record,ev,starts)
                        if check_rebound:
                            for triple in triples:
                                if left<=triple[0]['video_timestamp'] and triple[-1]['video_timestamp']<right:
                                    rebound.reconcile(events,triple,context,record)
                        if needs_switch:
                            from .operation import resolve_switches
                            resolve_switches(events,context,record)
                    continue
                if len(gaps)!=1 or len(found)<2:
                    continue
                gap=gaps[0]
                # Do not double count a previously resolved operation.
                if any(left<=e['video_timestamp']<right and e is not gap and e['state']=='CAST_CONFIRMED' for e in events):
                    continue
                if abs(sum(e['estimated_skill_cost'] for e in found)-(gap['cost_before']-gap['cost_after']))>1.2:
                    continue
                events.remove(gap)
                for e in found:
                    e.update(battle_id=gap['battle_id'],screenshot_paths=ev.save(e['video_timestamp']))
                    events.append(e)
                record['split']=True
    return report


def recover_slots(path,events,root,ev,drop):
    """Search for displaced EMPTY and subsequent refill around unresolved debits."""
    import cv2 as cv
    import json
    pending=[e for e in events if e['state']=='UNCERTAIN' and
             {'drop','persistent'}<=set(e['detection_evidence'])]
    report=[]
    if not pending:
        return report
    with (root/'logs/trace.jsonl').open(encoding='utf8') as fp, Video(path) as v:
        for f in map(json.loads,fp):
            same=[e for e in pending if abs(f['t']-e['video_timestamp'])<1e-5]
            e=same[0] if len(same)==1 else None
            if not e or f['source']!='raid' or not f['regions']['cards']['located']:
                continue
            t=f['t']
            x,y,r,b=f['boxes']['cards']
            w=r-x
            # Allow the hand's pitch to exceed the meter-based prediction.
            from .cards import letter_filters,letter_sample,faint_cycle
            filters=list(letter_filters())
            samples={i:[] for i in (1,2,3)}
            candidates={}
            selected=set()
            refill=set()
            count=0
            for u,frame in v.frames(max(0,t-.25),t+.72,hz=None):
                a=normalize(frame)
                count+=1
                roi=a[max(0,y-round((b-y)*.15)):b,x:min(a.shape[1],r+round(w*.1))]
                patch=cv.resize(roi,(250,92))
                gray=cv.cvtColor(patch,cv.COLOR_BGR2GRAY)
                for i in (1,2,3):
                    j=(i-1)*80
                    tile=gray[10:72,j:j+88]
                    samples[i].append((u,letter_sample(tile,filters)))
                    if e['skill_slot'] not in (None,i):
                        continue
                    red=cv.inRange(patch[52:77,j:j+76],(0,0,105),(115,115,255))
                    if u<=t+.26 and (red>0).mean()>.24:
                        selected.add(i)
                    if u<t-.04:
                        continue
                    q=cv.minMaxLoc(cv.matchTemplate(tile,raid.EMPTY[10:36,1:54],cv.TM_CCOEFF_NORMED))[1]
                    if q>.68 and u<=t+.55:
                        candidates.setdefault(i,[]).append(u)
                    elif i in candidates and tile.std()>35 and q<.45:
                        refill.add(i)
            valid=[i for i,ts in candidates.items() if i in refill and
                   (len(ts)>=2 or i in selected) and not any(other is not e and
                   other['skill_slot']==i and other['state']=='CAST_CONFIRMED' and
                   abs(other['video_timestamp']-ts[0])<.25 for other in events)]
            report.append(dict(t=t,frames=count,empty=candidates,red=sorted(selected),refill=sorted(refill)))
            if len(valid)==1:
                e.update(skill_slot=valid[0],state='CAST_CONFIRMED',event_type='paid_cast',
                         confidence_score=.82,review_required=False)
                e['detection_evidence'].extend(['native_empty','refill'])
            elif not candidates:
                cycles={i:c for i,seq in samples.items() if (c:=faint_cycle(seq,t))}
                report[-1]['letter_cycles']=cycles
                if len(cycles)!=1 or any(other is not e and other['battle_id']==e['battle_id'] and
                        abs(other['video_timestamp']-t)<.7 and
                        ('drop' in other['detection_evidence'] or other['state']=='CAST_CONFIRMED')
                        for other in events):
                    continue
                slot,cycle=next(iter(cycles.items()))
                if e['skill_slot'] not in (None,slot) or e.get('estimated_skill_cost') is None:
                    continue
                e.update(skill_slot=slot,state='CAST_CONFIRMED',event_type='paid_cast',
                         card_change_timestamp=cycle['first'],confidence_score=.76,review_required=False)
                e['detection_evidence'].extend(['stable_empty_strokes','refill'])
    return report


def recover_interrupted(events,found,record,ev,starts):
    from bisect import bisect_right
    for hit in found:
        t=hit['video_timestamp']
        battle=bisect_right(starts,t)
        if not battle:
            continue
        if 'hud_return' in record.get('reasons',[]) and 'icon_exit' in hit['detection_evidence'] and (
                {'touch_flash','target_flash','target_strip'} & set(hit['detection_evidence'])) and not any(
                abs(e['video_timestamp']-t)<.5 for e in events):
            record.setdefault('uncovered',[]).append(t)
            events.append(dict(hit,battle_id=battle,screenshot_paths=ev.save(t)))
            continue
        if 'target_strip' not in hit['detection_evidence']:
            continue
        near=[e for e in events if e['battle_id']==battle and abs(e['video_timestamp']-t)<.42]
        if any(e['state']=='CAST_CONFIRMED' or 'drop' in e['detection_evidence'] for e in near):
            continue
        # The sampled interruption can lag the first observed native debit.
        # Do not cross the verified exit or consume a distinct activation.
        deadline=t
        if ('icon_exit' in hit['detection_evidence'] and hit.get('card_change_timestamp') is not None
                and not any(other is not hit and abs(other['video_timestamp']-t)<.42 for other in found)):
            deadline=hit['card_change_timestamp']
        links=[e for e in near if e['skill_slot']==hit['skill_slot'] and (
               'selection_interrupted' in e['detection_evidence'] and e['video_timestamp']<=deadline
               or 'rotation' in e['detection_evidence'] and e['video_timestamp']>=t)]
        if len(links)==1:
            record.setdefault('recovered',[]).append(links[0])
            events.remove(links[0])
            events.append(dict(hit,battle_id=battle,screenshot_paths=ev.save(t) or links[0]['screenshot_paths']))
