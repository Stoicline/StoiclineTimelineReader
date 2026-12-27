from .activation import Activations
from collections import deque
from enum import StrEnum
from statistics import median


class State(StrEnum):
    IDLE='IDLE'
    SELECTED='SELECTED'
    CANCELLED='CANCELLED'
    CAST_CANDIDATE='CAST_CANDIDATE'
    CAST_CONFIRMED='CAST_CONFIRMED'
    UNCERTAIN='UNCERTAIN'


class Machine:
    window=.85

    def __init__(self,window=.85,drop=.65,defer=False):
        self.defer=defer
        self.window=window
        self.drop=drop
        self.state=State.IDLE
        self.selected=None
        self.consumed=None
        self.history=deque(maxlen=3)
        self.pending=[]
        self.ops=Activations()
        self.last_cost_time=None

    def add(self,f,signal,slot=None,before=None):
        self.pending.append(dict(video_timestamp=f['t'],game_remaining_time=f['clock'],
            game_time_score=f['clock_score'],cost_before=before,cost_after=f['cost'],
            skill_slot=slot,detection_evidence=[signal],character_id=None,target=None))
        self.state=State.CAST_CANDIDATE

    def settle(self,t,flush=False):
        if self.defer and self.pending and (flush or t-self.pending[0]['video_timestamp']>self.window):
            self.associate({},True)
        ready=[]
        for e in self.pending[:]:
            signals=e['detection_evidence']
            confirmed='drop' in signals and ('rotation' in signals or 'stable_replacement' in signals) and 'persistent' in signals
            if not confirmed and not flush and t-e['video_timestamp']<=self.window:
                continue
            self.pending.remove(e)
            cancel=signals==['deselected']
            self.state=State.CAST_CONFIRMED if confirmed else (
                State.CANCELLED if cancel else State.UNCERTAIN)
            delta=round(e['cost_before']-e['cost_after'],2) if 'drop' in signals else None
            e.update(state=self.state,estimated_skill_cost=delta,review_required=not confirmed,
                     confidence_score=.9 if confirmed else (.55 if 'persistent' in signals else .32))
            e['event_type']='paid_cast' if confirmed else ('cancelled' if cancel else 'uncertain_activation')
            ready.append(e)
        return ready

    def associate(self,f,commit=False):
        from .association import assign,rotation_score
        def signals(key):
            return [e for e in self.pending if key in e['detection_evidence']]
        debits=[e for e in signals('drop') if 'rotation' not in e['detection_evidence']]
        turns=[e for e in signals('rotation') if 'drop' not in e['detection_evidence']]
        def weight(e,r):
            return rotation_score(e,(r['video_timestamp'],r['skill_slot']),self.window)
        # Online preview is immediate. Offline defer rotation decisions until
        # a window closes, so later debits compete for the same EMPTY.
        pairs=assign(debits,turns,weight) if commit or not self.defer else []
        for e,r in pairs:
            e['skill_slot']=r['skill_slot']
            e['detection_evidence'].extend(r['detection_evidence'])
            if 'selection_end' in r['detection_evidence']:
                e['detection_evidence']=list(dict.fromkeys(e['detection_evidence']))
            e['rotation_timestamp']=r['video_timestamp']
            self.pending.remove(r)
        ends=signals('deselected')
        operations=[e for e in self.pending if ('drop' in e['detection_evidence'] or
                    'rotation' in e['detection_evidence']) and 'selection_end' not in e['detection_evidence']]
        def release(s,e):
            d=e['video_timestamp']-s['video_timestamp']
            if e['skill_slot'] not in (None,s['skill_slot']) or not -.45<=d<=.14:
                return 0
            return 1-abs(d)
        for s,e in assign(ends,operations,release):
            e['skill_slot']=s['skill_slot']
            e['detection_evidence'].append('selection_end')
            self.pending.remove(s)
        for i in f.get('refills',[]):
            eligible=[e for e in signals('persistent') if e['skill_slot']==i and
                      'selection_end' in e['detection_evidence']]
            if len(eligible)==1:
                eligible[0]['detection_evidence'].append('stable_replacement')

    def step(self,f):
        t,c,slot=f['t'],f['cost'],f['selected']
        self.ops.observe(f)
        ready=self.settle(t)
        if slot!=self.consumed:
            self.consumed=None
        if self.selected and self.selected!=slot:
            self.add(f,'deselected',self.selected)
        self.selected=None if self.consumed else slot
        if c is not None:
            if self.last_cost_time is not None and t-self.last_cost_time>self.window:
                self.history.clear()
            previous_time=self.last_cost_time
            self.last_cost_time=t
            for e in self.pending:
                sig=e['detection_evidence']
                if 'drop' in sig and 'persistent' not in sig and 'rebound' not in sig:
                    sig.append('persistent' if c<=e['cost_before']-self.drop*.65 else 'rebound')
            before=median(self.history) if self.history else c
            if before-c>=self.drop:
                # Use the last observed cost if it agrees with the robust baseline.
                if abs(self.history[-1]-before)<=.25 and self.history[-1]-c>=self.drop:
                    before=self.history[-1]
                self.add(f,'drop',slot,before)
                if self.history[-1]==before:
                    self.pending[-1]['cost_before_timestamp']=previous_time
                self.history.clear()
            self.history.append(c)
        for i in f['rotations']:
            if i==self.selected:
                self.consumed=i
                self.selected=None
            if f.get('markers'):
                activation=self.ops.confirm(f,i)
                if activation:
                    self.pending=[e for e in self.pending if not (
                        e['skill_slot']==i and e['detection_evidence']==['deselected'])]
                    if f.get('lifecycle'):
                        f['lifecycle'][i-1]='REACTIVATED' if activation['event_type']=='followup_activation' else 'ACTIVATED'
                    ready.append(activation)
                    continue
            self.add(f,'rotation',i)
            match=self.pending[-1]
            if i in f.get('masked',[]):
                match['detection_evidence'].append('partial_empty_after_overlay')
        self.associate(f)
        # Preserve selection -> EMPTY -> stable refill even without a cost
        # reading or debit. A free cast remains reviewable, never infer cost.
        for e in self.pending:
            sig=e['detection_evidence']
            if ('selection_end' in sig and 'rotation' in sig and 'drop' not in sig
                    and 'refill' not in sig and f.get('cards')
                    and f['cards'][e['skill_slot']-1] in ('normal','gray','rotated')):
                sig.append('refill')
        ready.extend(self.settle(t))
        if self.pending:
            self.state=State.CAST_CANDIDATE
        elif slot:
            self.state=State.SELECTED
        elif not ready:
            self.state=State.IDLE
        return ready

    def interrupt(self,f):
        if self.selected:
            self.add(f,'selection_interrupted',self.selected)
        events=self.settle(f['t'],True)
        self.__init__(self.window,self.drop,self.defer)
        return events
