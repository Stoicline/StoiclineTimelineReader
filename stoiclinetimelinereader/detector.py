from .resweep import refine,recover_slots
from .segments import scene
from .offline import replay,finalize,align
from .activation import visual
import json
from contextlib import ExitStack
from .evaluate import coverage
import sys
import time
import traceback
from pathlib import Path
from .cards import Cards
from .lifecycle import Hand
from .battle import Battle,Phase
from .extensions import Observer
from .hud import HUD
from .geometry import Viewport
from .state_machine import Machine
from .evidence import Evidence
from .video import Video
from .exporter import export


def analyze(path,output,start=0,end=None,hz=10,manual=None,limit=300,mb=80,observer: Observer | None=None, *, window=.85,drop=.65,change=.43,burst_hz=None,debug=None):
    started=time.perf_counter()
    root=Path(output)
    root.mkdir(parents=True,exist_ok=True)
    if any(root.iterdir()):
        raise ValueError('输出目录非空，请指定新目录以保护原有结果')
    for name in ('logs','evidence'):
        (root/name).mkdir()
    with (root/'logs/run.log').open('w',encoding='utf8') as log:
        try:
            log.write(f'{time.ctime()} start={start} end={end} hz={hz}\n')
            with ExitStack() as stack, Video(path) as video, (root/'logs/trace.jsonl').open('w',encoding='utf8') as trace:
                ev=Evidence(root,burst_hz or hz,limit,mb,window)
                if debug:
                    video.debug=True
                    (root/'debug').mkdir()
                    debug.start(stack.enter_context((root/'debug/samples.csv').open('w',encoding='utf8',newline='')))
                summary,events=scan(video,ev,trace,log,start,end,hz,manual,observer,window,drop,change,burst_hz,debug)
            log.write(f'{time.ctime()} decode complete\n')
            log.flush()
            result=export(root,events,summary,ev,started)
            if observer is not None:
                for event in events:
                    observer.on_event(event)
            return result
        except BaseException:
            traceback.print_exc(file=log)
            raise


def scan(video,ev,trace,log,start,end,hz,manual,observer,window,drop,change,burst_hz,debug):
    from .native_clock import Reader
    reader=Reader()
    from .clock_support import Support
    support=Support()
    hud=HUD(manual)
    viewport=Viewport()
    gaps=[]
    profiles=set()
    counts=dict.fromkeys(('cost','cards','timer','boss'),0)
    gap=None
    burst=[-1,burst_hz] if burst_hz else None
    machine=Machine(window,drop)
    cards=Cards(change)
    life=Hand()
    events=[]
    stages=[]
    active=False
    lost=None
    last=None
    battle=Battle()
    waiting=[]
    stats=dict(video=video.info,start=start,end=end,hz=hz,samples=0,battles=0,
               hud_misses=0,unknown_cost=0,unknown_timer=0,stages=stages)
    progress=-1

    def stage(t,kind):
        stages.append(dict(t=t,kind=kind,battle_id=stats['battles'],images=ev.save(t,True)))
        log.write(f'{t} {kind}\n')

    def record(batch):
        for e in batch:
            e['battle_id']=stats['battles']
            events.append(e)
            waiting.append(e)

    def snapshots(t):
        while waiting and t-waiting[0]['video_timestamp']>=.28:
            e=waiting.pop(0)
            e['screenshot_paths']=ev.save(e['video_timestamp'])

    for t,frame in video.frames(start,end,hz,burst=burst):
        first=len(events)
        a,mapping=viewport.project(frame,(video.info['width'],video.info['height']))
        ev.push(t,a)
        snapshots(t)
        if int(t)//10!=progress:
            progress=int(t)//10
            print(f"视频 {t:.2f} / {end or video.info['duration'] or '?'} 秒 · 事件 {len(events)}",file=sys.stderr)
        stats['samples']+=1
        left,_,right,_=mapping.content
        padded=min(left,mapping.decoded[0]-right)>.04*mapping.decoded[0]
        f,hand=hud.observe(a,t,side_padded=padded)
        profiles.add(f["source"])
        f['content_decoded']=mapping.content
        f['decoded_size']=mapping.decoded
        for key,region in f['regions'].items():
            counts[key]+=int(region['located'])
            region['raw_box']=[round(z,2) for z in mapping.box(region['box'],'canvas','raw')]
        f['t']=t
        if not manual:
            reader.observe(video,mapping,f)
        f['time_source']='observed' if f['clock'] else 'unknown'
        f['frame_index']=getattr(video,'frame_index',None)
        f['scene']=scene(a)
        if not manual:
            support.observe(video,f,reader.glyphs)
        f['hud_visible']=f['visible']
        battle.observe(f,a)
        new=not stats["battles"] and f["visible"]
        f['preview_battle_state']=battle.state
        if not f['visible'] and gap is None:
            gap=t
        elif f['visible'] and gap is not None:
            gaps.append([gap,t])
            gap=None
        if active and last and t-last['t']>max(.9,2.1/hz) and lost is None:
            record(machine.interrupt(last))
            stage(last['t'],'pts_gap')
            active=False
            cards=Cards(change)
            life=Hand()
        if not f['visible']:
            stats['hud_misses']+=1
            if active and lost is None:
                lost=t
                stage(t,'hud_lost')
                record(machine.interrupt(last))
                cards=Cards(change)
                life=Hand()
            if stats['samples']==1:
                stage(t,'search')
        else:
            if new:
                stats['battles']+=1
                stage(t,'battle_start')
            elif not active:
                stage(t,'resume_after_cut')
            elif lost is not None:
                stage(t,'hud_restored')
                if last['cost'] is not None and f['cost'] is not None and last['cost']-f['cost']>=drop:
                    machine.add(f,'gap_cost_change',before=last['cost'])
            active=True
            lost=None
            stats['unknown_cost']+=int(f['cost'] is None)
            stats['unknown_timer']+=int(f['clock'] is None)
            if f['regions']['cards']['located']:
                f['cards'],f['rotations'],f['selected']=cards.raid(hand,t) if f['source']=='raid' else cards.observe(hand)
                if f['source']=='raid' and cards.lettering:
                    f['lettering']=cards.lettering
                f['masked']=cards.masked if f['source']=='raid' else []
                f['changes']=cards.changes
            else:
                f.update(cards=['obscured']*3,rotations=[],selected=machine.selected,changes=[None]*3)
            if f['source']=='raid' and f['regions']['cards']['located']:
                f['markers']=visual(a,f['boxes']['cards'])
            life.update(f)
            c=f['cost']
            prev=last['cost'] if last and last['visible'] and machine.history else None
            if c is None:
                status='unknown'
            elif prev is not None and c<prev-drop:
                status='drop'
            elif c>=9.92:
                status='cap'
            elif prev is None:
                status='initial'
            else:
                status='rising' if c>prev+.03 else 'steady_or_noise'
            f['cost_state']=status
            batch=machine.step(f)
            for event in batch:
                i=event['skill_slot']
                if i and event.get('event_type')=='paid_cast':
                    f['lifecycle'][i-1]='ACTIVATED'
            record(batch)
            last=f
        f['state']=machine.state
        if burst and (f.get('rotations') or f.get('cost_state')=='drop' or
                      'transition' in f.get('cards',[]) or f.get('selected')):
            burst[0]=t+min(window,.6)
        if debug:
            debug.sample(ev.root/'debug',video.raw,a,f,[(e['video_timestamp'],e['state'],e['detection_evidence']) for e in events[first:]])
        if observer is not None:
            observer.on_sample(stats['battles'] if active else 0,a,f)
        observation={k:v for k,v in f.items() if k not in ('state','lifecycle','refills')}
        if f['visible'] and f['source']=='raid' and f['regions']['cost']['located'] and hud.due('capacity',.35):
            from .rail_slots import measure
            observation['rail_geometry']=measure(a,f['boxes']['cost'])
        observation['card_digits']=[0 if z>.86 else None for z,_ in f.get('markers',([(0,0)]*3,False))[0]]
        if f['visible'] and f['source']=='raid' and f['regions']['cards']['located']:
            from .prices import read as read_prices
            observation['prices']=read_prices(a,f['boxes']['cards'])
        observation['refills']=f.get('refills',[])
        observation['interface']='panel' if f['scene']['pause'] else 'combat' if f['visible'] else 'unknown'
        observation['occluded']=[k for k,r in f['regions'].items() if not r['located']]
        if not f['regions']['cards']['located'] or not f['visible']:
            observation.update(cards=['obscured']*3,selected=None,changes=[None]*3,rotations=[])
        trace.write(json.dumps(observation)+'\n')
    if not stats['samples']:
        raise ValueError('指定范围内没有视频帧')
    if active:
        record(machine.interrupt(last))
        stage(t,'range_end')
    battle.state=Phase.FINISHED
    stats["final_battle_state"]=battle.state
    snapshots(float('inf'))
    if not stats['battles']:
        log.write('未定位战斗 HUD，请检查输入或使用 calibrate\n')
    if gap is not None:
        gaps.append([gap,end or video.info['duration'] or t])
    stats.update(unobservable=gaps,region_samples=counts,observable=bool(stats['battles']),
                 region_coverage={k:n/stats['samples'] for k,n in counts.items()})
    trace.flush()
    events=replay(ev.root,stats,events,window,drop,hz)
    if not manual and 'raid' in profiles:
        stats['rescans']=refine(video.path,events,ev,start,min(end or t+.001,t+.001),drop)
        stats['slot_rescans']=recover_slots(video.path,events,ev.root,ev,drop)
    align(ev.root,stats,events,video.path,ev,drop)
    finalize(ev.root,stats,events)
    stats.update(coverage(stats),window=window,drop=drop,card_change=change,burst_hz=burst_hz,
                 review_count=sum(e['review_required'] for e in events))
    return stats,events
