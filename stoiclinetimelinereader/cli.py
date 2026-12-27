import argparse
import json
import sys
import math
from pathlib import Path
import cv2 as cv
from .debug import Debug,KINDS
from .evaluate import evaluate
from .video import Video,extract
from .hud import HUD,normalize,calibrate,config
from .detector import analyze


def main():
    cv.setNumThreads(1)
    p=argparse.ArgumentParser(description='StoiclineTimelineReader · 离线战斗视频分析')
    subs=p.add_subparsers(dest='action',required=True)
    metrics=subs.add_parser('evaluate',help='读出率及独立人工标注评估')
    metrics.add_argument('directory')
    metrics.add_argument('--labels')
    metrics.add_argument('--tolerance',type=float,default=.3)
    for cmd,title in [('analyze','完整分析'),('rescan','重扫区间 [start,end)'),
                      ('inspect','检查元数据和 HUD'),('calibrate','手动框选区域'),('extract','提取原分辨率帧')]:
        q=subs.add_parser(cmd,help=title,description=title)
        q.add_argument('video')
        if cmd!='extract':
            q.add_argument('--config',help='校准 JSON 路径，默认使用视频旁的 .hud.json')
        if cmd in ('analyze','rescan'):
            q.add_argument('--output',default='results' if cmd=='analyze' else 'results-rescan')
            q.add_argument('--debug',choices=KINDS,help='开启稀疏诊断，配合 rescan 限定时间')
            q.add_argument('--window',type=float,default=.85)
            q.add_argument('--drop',type=float,default=.65)
            q.add_argument('--change',type=float,default=.43)
            q.add_argument('--burst-hz',type=int,help='疑似事件时短时加密，最高 30')
            q.add_argument('--hz',type=int,choices=range(2,31),default=10,metavar='2..30')
            q.add_argument('--max-images',type=int,default=300)
            q.add_argument('--max-mb',type=float,default=80,help='JPEG 总上限 MiB')
        if cmd=='rescan':
            for flag in ('--start','--end'):
                q.add_argument(flag,type=float,required=True,help='视频秒数')
        if cmd in ('extract','inspect','calibrate'):
            q.add_argument('--at',type=float,default=0,help='视频秒数')
        if cmd=='extract':
            q.add_argument('--output',default='frame.jpg')
    a=p.parse_args()
    try:
        start=getattr(a,'start',getattr(a,'at',0))
        end=getattr(a,'end',None)
        if not math.isfinite(start) or start<0 or end is not None and (not math.isfinite(end) or end<=start):
            raise ValueError('时间范围无效')
        if a.action=='evaluate':
            print(json.dumps(evaluate(a.directory,a.labels,a.tolerance),ensure_ascii=False,indent=2))
            return
        if a.action=='extract':
            print('实际视频秒数',extract(a.video,start,a.output))
            return
        path=Path(a.config or (a.video+'.hud.json'))
        if a.action=='calibrate':
            with Video(a.video) as v:
                for _,frame in v.frames(start):
                    print('依次框选费用条内部、三张卡整体、倒计时、Boss 血条。回车确认。')
                    calibrate(normalize(frame),path)
                    print(path)
                    return
            raise ValueError('该时间无帧')
        manual=config(path) if a.config or path.exists() else None
        if a.action=='inspect':
            with Video(a.video) as v:
                hud=HUD(manual)
                result=dict(video=v.info)
                for t,frame in v.frames(start,hz=1):
                    f,_=hud.observe(normalize(frame),t)
                    result.update(timestamp=t,hud=f)
                    if f['visible']:
                        break
                if 'hud' not in result:
                    raise ValueError('该时间无帧')
        else:
            if min(a.max_images,a.max_mb)<0 or not math.isfinite(a.max_mb):
                raise ValueError('截图上限无效')
            if not (.1<=a.window<=2 and .05<=a.drop<=10 and .01<=a.change<=2 and
                    (a.burst_hz is None or a.hz<a.burst_hz<=30)):
                raise ValueError('参数范围 window 0.1–2，drop 0.05–10，change 0.01–2，hz < burst-hz ≤ 30')
            result=analyze(a.video,a.output,start,end,a.hz,manual,a.max_images,a.max_mb,
                           window=a.window,drop=a.drop,change=a.change,burst_hz=a.burst_hz,
                           debug=Debug(a.debug) if a.debug else None)
            if not result['battles']:
                print('未发现战斗 HUD，请使用 inspect 或 calibrate',file=sys.stderr)
            result={k:v for k,v in result.items() if k!='stages'}
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print('错误',exc,file=sys.stderr)
        return 1


if __name__=='__main__':
    sys.exit(main())
