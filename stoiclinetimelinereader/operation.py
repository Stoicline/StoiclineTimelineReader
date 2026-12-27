"""Independent targeting-strip and post-debit card observations."""
from collections import deque
import cv2 as cv
import numpy as np


def hand_sample(t,roi):
    hand=cv.resize(roi,(228,80))
    b,g,r=hand[48:72].astype('float32').transpose(2,0,1)
    red=(r>115)&(r>1.7*g)&(r>1.25*b)
    strips=tuple(bool((red[:,x:x+72].sum(1)>=43).sum()>=3) for x in (0,76,152))
    gray=cv.cvtColor(hand,cv.COLOR_BGR2GRAY)
    icons=[cv.resize(gray[8:43,x+10:x+65],(14,10)) for x in (0,76,152)]
    # A touch halo sometimes masks the cancel strip. Require an isolated
    # highlight with simultaneous dimming of the other two cards.
    panel=cv.resize(hand[:48],(228,48))
    b,g,r=panel.astype('float32').transpose(2,0,1)
    blue=(b>195)&(g>135)&(r>95)&(b-r>27)
    touch=[float(blue[3:46,x+8:x+68].mean()) for x in (0,76,152)]
    return t,strips,icons,touch


def target(samples,t):
    hits=[]
    for i in range(3):
        before=[(u,a[i]) for u,s,a,_ in samples if -.25<=u-t<=.035 and s[i] and sum(s)==1]
        after=[(u,a[i]) for u,s,a,_ in samples if .05<=u-t<=.38 and not s[i]]
        if len(after)<2:
            continue
        press=[(u,a[i]) for u,s,a,touch in samples if -.23<=u-t<=0 and touch[i]>.14
               and sum(x>.10 for x in touch)==1 and
               all(a[j].mean()<92 for j in range(3) if j!=i)]
        reason='target_strip'
        if len(before)<2 or before[-1][0]<t-.09:
            # A brief isolated white flash can replace the targeting strip.
            # Bridge only the same slot while both neighbours are still dim.
            source=before if len(before)>=2 else press
            if len(source)<2:
                continue
            before=source
            if before[-1][0]<t-.12 or source is not press:
                flashes=[u for u,s,a,_ in samples if before[-1][0]<u<=t
                         and t-u<=.12 and u-before[-1][0]<=.07 and not any(s)
                         and a[i].mean()>230 and all(a[j].mean()<92 for j in range(3) if j!=i)]
                if not flashes:
                    continue
                reason='target_flash' if source is not press else 'touch_flash'
            else:
                reason='isolated_touch'
        refs=[before[0][1],before[-1][1]]
        changed=[u for u,a in after if u>before[-1][0] and
                 max(cv.absdiff(icon,a).mean() for icon in refs)>35]
        if len(changed)>=2:
            hits.append((i+1,before[-1][0],changed[0],reason))
    return hits[0] if len(hits)==1 else None


def resolve_exits(frames,events):
    """A release cannot be ruled out by a disappearing highlight alone."""
    exits=deque(sorted((e for e in events if e['state']=='CANCELLED'),key=lambda e:e['video_timestamp']))
    history=deque(maxlen=160)
    def resolve(e):
        t,i=e['video_timestamp'],e['skill_slot']
        pre=[f for f in history if 0<t-f['t']<=.36 and f.get('selected')==i]
        post=[f for f in history if 0<=f['t']-t<=.42]
        changed=any(f.get('selected') not in (None,i) for f in post[:2])
        turns=any(i in f.get('rotations',[]) for f in post)
        costs=[f['cost'] for f in pre if f['cost'] is not None]
        observed=[f for f in post if f['visible'] and not f['scene']['pause'] and
                  f['cards'][i-1] in ('normal','gray') and f['cost'] is not None]
        retained=(costs and len(observed)>=2 and not turns and not changed and
                  all(f['cost']>=costs[-1]-.3 for f in observed))
        e['selection_end_timestamp']=t
        e['operation_state']='SWITCHED' if changed else 'CANCELLED' if retained else 'UNKNOWN'
        if not retained:
            e.update(state='UNCERTAIN',event_type='switch' if changed else 'uncertain_activation',
                     review_required=True,confidence_score=.3)
        else:
            e['review_required']=False
            e['detection_evidence'].append('retained_card_no_debit')
    for f in frames:
        if not exits:
            break
        history.append(f)
        while exits and f['t']>=exits[0]['video_timestamp']+.42:
            resolve(exits.popleft())
    while exits:
        resolve(exits.popleft())


def retained_switch(event,context,casts):
    """Resolve a switch only with both portraits and one independent payment."""
    if event.get('operation_state')!='SWITCHED' or event['state']!='UNCERTAIN':
        return None
    t=event['video_timestamp']
    slot=event['skill_slot']
    if not slot:
        return None
    paid=[e for e in casts if e['state']=='CAST_CONFIRMED' and e['battle_id']==event['battle_id']
          and t-.3<=e['video_timestamp']<=t+.6]
    if len(paid)!=1 or not paid[0].get('skill_slot') or paid[0]['skill_slot']==slot:
        return None
    release=paid[0]['video_timestamp']
    if release<=t or not {'target_strip','persistent','icon_exit'}<=set(paid[0]['detection_evidence']):
        return None
    i=slot-1
    j=paid[0]['skill_slot']-1
    frames=context.get('frames',[])
    old=[(u,a) for u,s,a in frames if t-.25<=u<t and s[i] and sum(s)==1]
    new=[(u,a) for u,s,a in frames if t-.12<=u<=release and s[j] and sum(s)==1]
    if len(old)<2 or len(new)<2 or not 0<new[0][0]-old[-1][0]<=.09:
        return None
    start=new[0][0]
    drops=[v for v in context['drops'] if old[0][0]<=v<=release+.18]
    if len(drops)!=1 or abs(drops[0]-release)>.08:
        return None
    if any(s==slot and old[0][0]<=u<=release+.25 for u,s in context['rotations']):
        return None
    costs=[(u,v) for u,v in context['costs'] if old[0][0]<=u<drops[0]]
    if (len(costs)<3 or costs[0][0]>=start or drops[0]-costs[-1][0]>.08
            or any(v-u>.09 for (u,_),(v,_) in zip(costs,costs[1:]))
            or min(v for u,v in costs)<costs[0][1]-.3):
        return None
    # Selected portraits slide up. Match texture inside the unselected card,
    # invariant to the change in brightness and the vertical displacement.
    x=i*76
    template=old[-1][1][9:39,x+16:x+58]
    if template.std()<12:
        return None
    def same(panel):
        roi=panel[:66,x:x+76]
        return cv.minMaxLoc(cv.matchTemplate(roi,template,cv.TM_CCOEFF_NORMED))[1]
    during=[same(a) for u,a in new if u<drops[0]]
    later=[same(a) for u,s,a in frames if release+.04<=u<=release+.32 and not s[i]]
    if sum(q>.72 for q in during)<2 or sum(q>.72 for q in later)<2:
        return None
    return dict(switch_timestamp=start,next_slot=j+1,debit_timestamp=drops[0],
                retained_during=round(float(max(during)),3),retained_after=round(float(max(later)),3))


def resolve_switches(events,context,record):
    for event in events:
        evidence=retained_switch(event,context,events)
        if not evidence:
            continue
        record.setdefault('switches',[]).append(dict(original=event.copy(),proof=evidence))
        event.update(state='CANCELLED',event_type='cancelled',operation_state='SWITCHED',
                     review_required=False,confidence_score=.81,switch_proof=evidence,
                     selection_end_timestamp=evidence['switch_timestamp'],
                     detection_evidence=[*event['detection_evidence'],'portrait_retained','other_slot_paid'])


def assess_rotation(event,detail):
    """Weak EMPTY inside a panel is not proof of either a cast or a cancel."""
    if not detail or event['state']!='UNCERTAIN' or event['detection_evidence']!=['rotation']:
        return
    event['empty_detail']=detail
    if detail['strokes']<.2 and (detail['mean']>145 or
            (detail['x'] in (0,1,22,23) and (detail['y']<12 or detail['y']>24))):
        event.update(operation_state='OCCLUDED',review_reason='possible_panel_overlay')
    elif detail['strokes']>.35:
        event['review_reason']='empty_without_payment'
    else:
        event['review_reason']='ambiguous_card_change'
