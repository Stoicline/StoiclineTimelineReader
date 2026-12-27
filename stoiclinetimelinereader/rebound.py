"""Reconcile a committed card whose targeting strip reappears during playback."""
from .cards import letter_filters,letter_sample


def candidates(ordered):
    """Only unresolved orphan payments. Never replace an attributed cast."""
    for first,pay,tail in zip(ordered,ordered[1:],ordered[2:]):
        if not first['battle_id']==pay['battle_id']==tail['battle_id']:
            continue
        if (first['state']!='UNCERTAIN' or first['detection_evidence']!=['deselected']
            or not first['skill_slot'] or tail['skill_slot']!=first['skill_slot']
            or tail['state'] not in ('CANCELLED','UNCERTAIN')
            or 'deselected' not in tail['detection_evidence']
            or pay['state']!='UNCERTAIN' or pay['skill_slot'] is not None
            or set(pay['detection_evidence'])!={'drop','persistent'}):
            continue
        t,d,u=(e['video_timestamp'] for e in (first,pay,tail))
        if 0<d-t<=.45 and 0<u-d<=1.1:
            yield first,pay,tail


def proof(samples,debits,t,d,u):
    """Samples: PTS, selection mask, icon means, EMPTY peak and refill texture."""
    if len(debits)!=1 or abs(debits[0]-d)>.11:
        return
    charge=debits[0]
    if not samples or any(b[0]-a[0]>.085 for a,b in zip(samples,samples[1:])):
        return
    if any(r[1]=='other' for r in samples):
        return
    runs=[]
    for i,row in enumerate(samples):
        if row[1]=='self':
            if not i or samples[i-1][1]!='self':
                runs.append([])
            runs[-1].append(i)
    if len(runs)!=2 or min(map(len,runs))<2 or runs[-1][-1]+1>=len(samples):
        return
    a,b=runs
    end=samples[a[-1]+1][0]
    exit_time=samples[b[-1]+1][0]
    if not (abs(t-end)<=.11 and abs(u-exit_time)<=.11 and end<charge<samples[b[0]][0]):
        return
    # A genuine second targeting attempt dims the other two slots again.
    baseline=max(samples[i][3] for i in a[-2:])
    if any(samples[i][3]<baseline+35 for i in b):
        return
    flash=samples[a[-1]+1:a[-1]+3]
    if not all(r[0]<charge and r[2]>max(195,samples[a[-1]][2]+55)
               and r[3]<baseline+20 for r in flash):
        return
    if any(r[4]>=.36 for r in samples[a[-1]+1:b[0]]):
        return
    hits=[r for r in samples[b[-1]+1:] if r[4]>=.36 and 0<=r[0]-exit_time<=.48]
    stable=[r for r in hits if sum(abs(h[5]-r[5])<=3 and abs(h[6]-r[6])<=3
                                    and abs(h[0]-r[0])<.24 for h in hits)>=3]
    if len(stable)<3 or stable[-1][0]-stable[0][0]<.06:
        return
    refill=[r for r in samples if r[0]>stable[-1][0] and r[4]<.31 and r[7]>18
            and abs(r[2]-samples[b[-1]][2])>35]
    for left,right in zip(refill,refill[1:]):
        if right[0]-left[0]<=.075 and abs(left[2]-right[2])<15:
            return dict(selection_timestamp=samples[a[0]][0],selection_end_timestamp=end,
                        cost_change_timestamp=charge,rebound_timestamp=samples[b[0]][0],
                        card_change_timestamp=exit_time,empty_timestamp=stable[0][0],
                        refill_timestamp=left[0])


def reconcile(events,triple,context,record):
    first,pay,tail=triple
    if not all(e in events for e in triple) or not list(candidates(triple)):
        return
    t,d,u=(e['video_timestamp'] for e in triple)
    if any(e not in triple and t-.2<=e['video_timestamp']<=u+.65 for e in events):
        return
    lo,hi=t-.32,u+.7
    payments=[v for v in context['drops'] if lo<=v<=hi]
    costs=[(v,c) for v,c in context['costs'] if lo<=v<=hi]
    if len(payments)!=1 or not costs or costs[0][0]>t-.1 or costs[-1][0]<u+.4:
        return
    if any(y-x>.11 for (x,_),(y,_) in zip(costs,costs[1:])):
        return
    slot=first['skill_slot']-1
    filters=list(letter_filters())
    samples=[]
    for v,strips,panel in context['frames']:
        if not lo<=v<=hi:
            continue
        active='other' if any(s for j,s in enumerate(strips) if j!=slot) else 'self' if strips[slot] else ''
        means=[float(panel[8:43,j+10:j+65].mean()) for j in (0,76,152)]
        icon=means.pop(slot)
        q,x,y,tile=letter_sample(panel[:62,76*slot:76*slot+84],filters)
        samples.append((v,active,icon,min(means),q,x,y,float(tile.std())))
    detail=proof(samples,payments,t,d,u)
    if not detail:
        return
    anchor=detail['cost_change_timestamp']
    prior=[p for p in costs if p[0]<anchor]
    after=[p for p in costs if p[0]>=anchor]
    if not prior or len(after)<2 or max(c for _,c in after[:2])>prior[-1][1]-.65:
        return
    net=round(prior[-1][1]-after[0][1],4)
    if abs(net-pay['estimated_skill_cost'])>.45:
        return
    record.setdefault('rebound_fusion',[]).append(dict(original=[e.copy() for e in triple],proof=detail))
    first.update(detail,video_timestamp=detail['selection_end_timestamp'],
                 state='CAST_CONFIRMED',operation_state='ACTIVATED',event_type='paid_cast',
                 cost_before_timestamp=prior[-1][0],cost_after_timestamp=anchor,
                 cost_before=prior[-1][1],cost_after=after[0][1],estimated_skill_cost=net,
                 confidence_score=.8,review_required=False,
                 detection_evidence=['selection_end','commit_flash','drop','persistent',
                                     'strip_rebound','stable_empty_strokes','refill'])
    events.remove(pay)
    events.remove(tail)
