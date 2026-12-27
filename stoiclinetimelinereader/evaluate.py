"""Offline scoring against independent, exhaustive annotations."""
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean

FIELDS='battle_id video_timestamp game_remaining_time skill_slot cost_before cost_after skill_cost event_type notes'.split()


def seconds(clock):
    if not clock:
        return None
    m,s=clock.split(':')
    if int(m)<0 or not 0<=float(s)<60:
        raise ValueError('倒计时应为 M:SS')
    return int(m)*60+float(s)


def labels(path):
    rows=[]
    with Path(path).open(encoding='utf-8-sig',newline='') as fp:
        reader=csv.DictReader(fp)
        if not set(FIELDS)<=set(reader.fieldnames or []):
            raise ValueError('标注表列不全，请使用 configs/annotations.csv')
        for row in reader:
            if row['event_type'] not in ('cast','sample','cancel','occlusion','pause'):
                raise ValueError(f'第 {reader.line_num} 行事件类型无效')
            row['battle_id']=int(row['battle_id'])
            row['skill_slot']=int(row['skill_slot']) if row['skill_slot'] else None
            if row['battle_id']<1 or row['skill_slot'] not in (1,2,3,None):
                raise ValueError('场次或槽位错误')
            seconds(row['game_remaining_time'])
            for key in ('video_timestamp','cost_before','cost_after','skill_cost'):
                v=float(row[key]) if row[key] else None
                if (v is None and key=='video_timestamp') or (v is not None and
                        (not math.isfinite(v) or v<(-10 if key in ('cost_before','cost_after') else 0) or (key!='video_timestamp' and v>10))):
                    raise ValueError(f'第 {reader.line_num} 行 {key} 无效')
                row[key]=v
            rows.append(row)
    if not rows:
        raise ValueError('空标注不能评估')
    return rows


def match(truth,preds,tolerance):
    # Within each battle, maximize chronological matches, then minimize total error.
    # A sparse Fenwick tree stores the best chain ending before each prediction.
    by_battle=defaultdict(list)
    for j,p in enumerate(preds):
        by_battle[p['battle_id']].append((p['video_timestamp'],j))
    from bisect import bisect_left,bisect_right
    pairs=[]
    for battle,group in by_battle.items():
        group.sort()
        times=[v for v,_ in group]
        tree=[(0,0.,-1)]*(len(group)+1)
        links=[]
        def best(k):
            entry=(0,0.,-1)
            while k:
                entry=max(entry,tree[k])
                k-=k&-k
            return entry
        for i,row in sorted(enumerate(truth),key=lambda pair:pair[1]['video_timestamp']):
            if row['battle_id']!=battle:
                continue
            t=row['video_timestamp']
            for k in reversed(range(bisect_left(times,t-tolerance-1e-8),
                                    bisect_right(times,t+tolerance+1e-8))):
                pt,j=group[k]
                if row['skill_slot'] is not None and row['skill_slot']!=preds[j]['skill_slot']:
                    continue
                count,neg,prev=best(k)
                links.append((i,j,prev))
                entry=(count+1,neg-abs(pt-t),len(links)-1)
                k+=1
                while k<len(tree):
                    tree[k]=max(tree[k],entry)
                    k+=k&-k
        node=best(len(group))[2]
        while node>=0:
            i,j,node=links[node]
            pairs.append((i,j))
    return sorted(pairs)


def ratio(x,y):
    return x/y if y else None


def score(truth,preds,tol):
    pairs=match(truth,preds,tol)
    tp=len(pairs)
    out=dict(tp=tp,fp=len(preds)-tp,fn=len(truth)-tp,
             precision=ratio(tp,len(preds)),recall=ratio(tp,len(truth)),
             f1=ratio(2*tp,len(truth)+len(preds)))
    for name,label,pred,convert in [('video_time','video_timestamp','video_timestamp',float),
            ('game_time','game_remaining_time','game_remaining_time',seconds),
            ('skill_cost','skill_cost','estimated_skill_cost',float)]:
        errors=[abs(convert(truth[i][label])-convert(preds[j][pred])) for i,j in pairs
                if truth[i][label] not in ('',None) and preds[j][pred] is not None]
        out[name+'_mae']=mean(errors) if errors else None
        out[name+'_n']=len(errors)
    used={j for _,j in pairs}
    found={i for i,_ in pairs}
    out['fp_event_ids']=[p['event_id'] for j,p in enumerate(preds) if j not in used]
    out['fn_times']=[r['video_timestamp'] for i,r in enumerate(truth) if i not in found]
    return out


def coverage(s):
    visible=s['samples']-s['hud_misses']
    return dict(hud_rate=ratio(visible,s['samples']),cost_rate=ratio(visible-s['unknown_cost'],visible),
                timer_rate=ratio(visible-s['unknown_timer'],visible))


def evaluate(root,annotations=None,tolerance=.3):
    root=Path(root)
    if not 0<tolerance<=5:
        raise ValueError('时间容差需在 (0,5] 秒')
    s=json.loads((root/'summary.json').read_text(encoding='utf8'))
    events=json.loads((root/'events.json').read_text(encoding='utf8'))
    out={**s,**coverage(s),'review_count':sum(e['review_required'] for e in events)}
    if annotations is None:
        return out
    rows=labels(annotations)
    if any(r['video_timestamp']<s['start'] or (s['end'] is not None and
           r['video_timestamp']>=s['end']) for r in rows):
        raise ValueError('标签超出分析区间')
    truth=[r for r in rows if r['event_type']=='cast']
    out['tolerance_seconds']=tolerance
    if truth:
        out['confirmed_only']=score(truth,[e for e in events if e['state']=='CAST_CONFIRMED'],tolerance)
        out['including_uncertain']=score(truth,[e for e in events if e['state']!='CANCELLED'],tolerance)
    # Sample labels are independently read from frames, never inferred from a cast.
    points=sorted((r['video_timestamp'],r['cost_before']) for r in rows
                  if r['event_type']=='sample' and r['cost_before'] is not None)
    errors=[]
    with (root/'logs/trace.jsonl').open(encoding='utf8') as fp:
        stream=map(json.loads,fp)
        prev,cur=None,next(stream,None)
        for t,c in points:
            while cur and cur['t']<t:
                prev,cur=cur,next(stream,None)
            nearest=min((f for f in (prev,cur) if f),key=lambda f:abs(f['t']-t))
            if abs(nearest['t']-t)<=.5/s['hz']+1e-6 and nearest['cost'] is not None:
                errors.append(abs(nearest['cost']-c))
    out.update(cost_bar_mae=mean(errors) if errors else None,cost_bar_n=len(errors),
               labeled_cost_samples=len(points))
    return out
