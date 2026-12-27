"""Ordered, optional one-to-one assignments within a short evidence window."""
from functools import lru_cache


def assign(left,right,weight,margin=.035):
    # Compare the best chain with the best chain excluding each chosen pair.
    # Unmatched signals have zero weight. Reject ties instead of guessing.
    scores=[[weight(a,b) for b in right] for a in left]
    def solve(block):
        @lru_cache(None)
        def best(i,j):
            if i==len(left) or j==len(right):
                return 0.,()
            options=[best(i+1,j),best(i,j+1)]
            if scores[i][j]>0 and (i,j)!=block:
                value,tail=best(i+1,j+1)
                options.append((value+scores[i][j],((i,j),)+tail))
            return max(options)
        return best(0,0)
    total,chain=solve(None)
    return [(left[i],right[j]) for i,j in chain if total-solve((i,j))[0]>margin]


def rotation_score(e,rotation,window=.85):
    u,slot=rotation
    if e['skill_slot'] not in (None,slot) or 'rebound' in e.get('detection_evidence',[]):
        return 0
    lag=u-e['video_timestamp']
    if abs(lag)>window:
        return 0
    return 1.4-abs(lag-.16)+(.35 if e['skill_slot']==slot else 0)
