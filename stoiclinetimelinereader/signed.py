"""Independent number and segmented rail observations in canvas coordinates."""
from pathlib import Path
import cv2 as cv
import numpy as np

with np.load(Path(__file__).with_name('numbers.npz')) as archive:
    BANK=archive['bank']


def number(a,box):
    x,y,r,b=box
    k=(r-x)/210
    if x<36*k or y<20*k:
        return None,0.
    panel=a[y-round(20*k):y+round(13*k),x-round(36*k):x]
    gray=cv.cvtColor(panel,cv.COLOR_BGR2GRAY)
    blue,green,red=panel.astype('float32').mean((0,1))
    negative=red>blue*1.18
    gray=cv.resize(gray,(36,33))
    scores=[cv.minMaxLoc(cv.matchTemplate(gray,q,cv.TM_CCOEFF_NORMED))[1] for q in BANK]
    if negative:
        scores[5:]=[0]*10
    else:
        scores[:5]=[0]*5
    i=int(np.argmax(scores))
    score=round(scores[i],3)
    ok=score>.77 and score-sorted(scores)[-2]>.035
    return i-5 if ok else None,max(0.,score)


def span(bar):
    # Fit nine repeated separators. No fixed screen width.
    b=bar.astype('float32').mean(0).max(1)
    widths=np.arange(round(len(b)*.94),round(len(b)*1.06)+1)
    idx=np.rint(widths[:,None]*np.arange(1,10)/10).astype(int)-1
    contrast=(b[idx-4]+b[idx+4])*.5-(b[idx]+b[idx+1])*.5
    scores=np.clip(contrast,-12,50).mean(1)
    return float(widths[scores.argmax()]/len(b)) if scores.max()>9 else None


def read(bar,digit,scale):
    b,g,r=cv.resize(bar,(240,12))[3:9].mean(0).T
    orange=(r>140)&(g>78)&(r>b*1.45)
    cyan=(b>140)&(g>100)&(b>r*1.35)&(g>r*1.2)
    neg=orange[:8].sum()>=3
    fill=orange if neg else cyan
    if not neg and np.percentile(b,90)<135 and np.median(b)<40:
        fill=(b>60)&(g>42)&(b>r*1.4)&(g>r*1.25)
    line=cv.morphologyEx(fill.astype('uint8')[None],cv.MORPH_CLOSE,np.ones((1,6),np.uint8))[0]
    gaps=np.flatnonzero(line==0)
    end=int(gaps[0]) if gaps.size else len(line)
    value=None
    if end and line[end:].sum()<=7 and (not neg or end>=3):
        # Exclude the bright moving playhead rather than its outer halo.
        length=end-(3.5 if scale>1.02 else 2)
        if not neg and 8<end<239:
            # White playhead has a local red-channel peak inside the cyan glow.
            peak=end-8+int(r[end-8:end].argmax())
            if (r[peak]>100 and g[peak]>180 and r[peak]-r[end]>40
                    and 1<length-peak<5 and r[peak-1]>.65*r[peak]):
                length=peak
        value=round((-1 if neg else 1)*min(10,max(1,length)/24/scale),2)
        if end==240 and scale<=1.02:
            value=10.
    elif not end and digit==0 and not line.any():
        value=0.
    conflict=digit is not None and value is not None and not digit-.16<=value<=digit+1.16
    return dict(number=digit,bar=value,bar_score=.85 if value is not None else 0.,
                fill='orange' if neg else 'cyan' if end else 'unknown',conflict=conflict)


def extended(image,box):
    """Measure a possible eleventh segment without changing the event detector."""
    x,y,r,b=box
    from .rail_slots import measure
    rail=measure(image,box)
    if rail and (rail['fill'] or 0)>10 and rail['capacity']>10:
        pitch=rail['pitch']*240/(r-x)
        if 21<pitch<25:
            return dict(value=rail['fill'],pitch=pitch,offset=0.,
                        capacity=rail['capacity'],end=rail['fill']*pitch)
    right=r+round((r-x)*.2)
    if x<0 or y<0 or b>len(image) or right>image.shape[1] or r-x<100 or b-y<5:
        return None
    blue,green,red=cv.resize(image[y:b,x:right],(288,12))[3:9].mean(0).T
    # Fit ten dividers independently of the right edge of the nominal ROI.
    dark=np.flatnonzero((blue<175)&(green<125))
    if not len(dark):
        return None
    marks=dark[np.r_[True,np.diff(dark)>1]]
    marks=marks[marks>10]
    if len(marks)<10:
        return None
    pitch,offset=np.polyfit(np.arange(1,11),marks[:10],1)
    if not 21<pitch<25 or abs(offset)>4 or np.max(np.abs(marks[:10]-pitch*np.arange(1,11)-offset))>2:
        return None
    start=int(marks[9])+4
    cyan=(blue>145)&(green>105)&(blue>red*1.3)&(green>red*1.12)
    if not cyan[start:start+7].all():
        return None
    ends=np.flatnonzero(~cyan[start:])
    if not len(ends):
        return None
    end=start+int(ends[0])
    if not 10.35<(end-offset)/pitch<11.22 or cyan[end:end+6].sum()>2:
        return None
    # Both readings must share the same divider spacing. The bright tip
    # extends about two normalized pixels beyond the filled portion.
    return dict(value=round(float((end-2-offset)/pitch),3),pitch=round(float(pitch),3),
                offset=round(float(offset),3),end=end)


def calibrate_pair(event,reading):
    """Use one pitch for the pair. Preserve the detector values for auditing."""
    if not reading or event.get('extended_rail') or event.get('cost_before')!=10:
        return
    after=event.get('cost_after')
    if after is None or not 0<after<9.5 or 'persistent' not in event.get('detection_evidence',[]):
        return
    pitch=reading['pitch']
    if not 21<pitch<25 or reading['end']>pitch*reading.get('capacity',11.22)+reading['offset']:
        return
    event['extended_rail']=dict(reading,original_before=10.,original_after=after)
    # Keep the measured difference independent of the estimated divider origin.
    before=reading['value']
    corrected=(24*after-reading['offset'])/pitch
    event.update(cost_before=before,cost_after=round(corrected,3))


def offset_read(bar,digit,scale):
    """Recover a clipped leading edge without treating a remote blue spot as fill."""
    if digit is not None and digit<0:
        return None
    h,w=bar.shape[:2]
    if w<100 or h<5:
        return None
    margin=round(w*.025)
    b,g,r=bar[h//3:h-h//3,:margin+5].mean(0).T
    cyan=(b>160)&(g>110)&(b>r*1.5)&(g>r*1.25)
    starts=np.flatnonzero(cyan)
    if not len(starts):
        return None
    i=int(starts[0])
    if not 0<i<=margin or not cyan[i:i+5].all():
        return None
    # Preserve cell pitch. Never extrapolate a full meter from the cut end.
    aligned=cv.copyMakeBorder(bar[:,i:],0,0,0,i,cv.BORDER_REPLICATE)
    result=read(aligned,digit,scale)
    if result['conflict'] or result['bar'] is None or not .5<result['bar']<9:
        return None
    result['offset_pixels']=i
    return result
