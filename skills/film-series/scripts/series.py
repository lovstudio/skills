#!/usr/bin/env python3
"""Assemble one approved edit from local media. No network or shell evaluation."""
import argparse
from array import array
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile
import wave

FPS = 24
STORY = ('title', 'observer', 'action', 'signature', 'sound', 'ending')
DEFAULTS = dict(width=2400, intro='original', voice=True, language='zh', fps=FPS)
MEDIA = {'.mov', '.mp4', '.mkv', '.webm', '.m4v'}
IMAGES = {'.jpg', '.jpeg', '.png', '.webp'}


def ensure(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def write(path, data):
    with path.open('x', encoding='utf8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')


def new(root, subject):
    ensure(subject.strip(), 'Empty subject')
    root.mkdir(parents=True, exist_ok=True)
    bible = root / 'series.json'
    if not bible.exists():
        write(bible, DEFAULTS)
    old = sorted(root.glob('ep-*/episode.json'))
    past = [read(p) for p in old]
    number = max([int(p.name[3:]) for p in root.glob('ep-*')
                  if p.name[3:].isdigit()] + [0]) + 1
    ep = root / ('ep-%03d' % number)
    ep.mkdir()
    (ep / 'media').mkdir()
    write(ep / 'episode.json', dict(subject=subject, format=read(bible),
          story=dict.fromkeys(STORY, ''), cover='media/cover.jpg',
          shots=[], stems=[], cues=[], credits={}, audition='', exceptions={}))
    write(ep / 'previous.json', [dict(subject=p['subject'], **p['story']) for p in past])
    print(ep)
    return ep


def run(*args, cwd=None):
    return sp.check_output([str(a) for a in args], cwd=cwd)


def ff(*args, cwd=None):
    return run('ffmpeg', '-nostdin', '-v', 'error', '-xerror', *args, cwd=cwd)


def probe(path):
    return json.loads(run('ffprobe', '-v', 'error', '-show_streams', '-of', 'json', path))['streams']


def whole(n, start=0):
    return type(n) is int and n >= start


def identity(s):
    return re.sub(r'[\W_]+', '', s.casefold())


def text(s):
    return isinstance(s, str) and bool(s.strip())


def local(ep, name):
    p = (ep / name).resolve()
    ensure(not Path(name).is_absolute() and ep.resolve() in p.parents and p.is_file(),
           'Missing or non-local input: ' + name)
    return p


def plan(ep):
    d = read(ep / 'episode.json')
    profile = read(ep.parent / 'series.json')
    fmt = d['format']
    for k in DEFAULTS:
        if fmt[k] != profile[k]:
            ensure(text(d['exceptions'].get(k)), 'Explain format change: ' + k)
    ensure(fmt['fps'] == FPS and whole(fmt['width'], 480) and fmt['width'] % 24 == 0,
           'Use 24 fps and width divisible by 24, at least 480')
    ensure(type(fmt['voice']) is bool and text(fmt['intro']), 'Invalid voice or intro')
    ensure(text(d['subject']), 'Missing subject')
    for k in STORY:
        ensure(text(d['story'][k]) and identity(d['story'][k]), 'Missing story.' + k)
    for path in ep.parent.glob('ep-*/episode.json'):
        if path.resolve() == (ep / 'episode.json').resolve():
            continue
        prev = read(path)['story']
        for k in ('title', 'signature', 'ending'):
            ensure(identity(prev[k]) != identity(d['story'][k]), 'Repeated ' + k + ' in ' + path.parent.name)
    ensure(len(d['shots']) >= 2 and d['shots'][0]['role'] == 'intro', 'First shot after cover must be intro')
    total = 1
    for i, s in enumerate(d['shots']):
        ensure(whole(s['frames'], 1) and whole(s.get('offset', 0)) and text(s['label']),
               'Invalid shot ' + str(i))
        ensure(s['role'] in ('intro','action','place','detail','return','credit'), 'Unknown role')
        s['at'] = total
        total += s['frames']
    ensure(any(s['role'] != 'intro' for s in d['shots']), 'Missing main sequence')
    last = 0
    for a, b, line in d['cues']:
        ensure(whole(a, last) and whole(b, a+1) and b <= total and text(line)
               and not any(c in line for c in '\n\r{}<>\\') and len(line) <= 64, 'Invalid cue: ' + str(line))
        last = b
    ensure(d['stems'] and any(s['role'] == 'bed' for s in d['stems']), 'Missing music or ambience')
    ensure(all(s['role'] in ('voice', 'bed') and text(s['label']) for s in d['stems']), 'Invalid stem')
    voiced = any(s['role'] == 'voice' for s in d['stems'])
    ensure(fmt['voice'] == voiced and (not voiced or d['cues']), 'Voice, subtitles and format disagree')
    ensure(text(d['audition']), 'Record a listening note or the reason for an intentional silent narrative')
    d['frames'] = total
    return d


def check(ep):
    d = plan(ep)
    files = [d['cover']] + [s['file'] for s in d['shots'] + d['stems']]
    for name in set(files):
        p = local(ep, name)
        c = d['credits'].get(name, {})
        ensure(text(c.get('source')) and c.get('use') in ('original','licensed','review')
               and text(c.get('basis')), 'Missing provenance or use: '+name)
        if name == d['cover']:
            ensure(p.suffix.lower() in ('.jpg','.jpeg') and probe(p)[0]['codec_name']=='mjpeg', 'Use a JPEG cover')
    for s in d['shots']:
        suffix = Path(s['file']).suffix.lower()
        ensure(suffix in MEDIA or (suffix in IMAGES and not s.get('offset')), 'Unsupported source or still offset')
        ensure(suffix not in IMAGES or s['file'] != d['cover'], 'Do not reuse cover as footage')
    for s in d['stems']:
        with wave.open(str(local(ep, s['file'])), 'rb') as w:
            ensure((w.getframerate(), w.getsampwidth(), w.getnchannels()) == (48000,2,2)
                   and w.getnframes() == d['frames']*2000, 'Need full-length stereo PCM16 at 48 kHz: '+s['file'])
            peak = 0
            while True:
                buf = w.readframes(48000)
                if not buf:
                    break
                samples = array('h', buf)
                if sys.byteorder != 'little':
                    samples.byteswap()
                peak = max(peak, max(samples), -min(samples))
            ensure(peak > 30, 'Silent stem: '+s['file'])
    d['review_only'] = sorted(k for k in set(files) if d['credits'][k]['use'] == 'review')
    return d


def clock(f):
    ms = round(f * 1000 / FPS)
    return '%02d:%02d:%02d,%03d' % (ms//3600000, ms//60000%60, ms//1000%60, ms%1000)


def subtitles(d):
    return '\n\n'.join('%d\n%s --> %s\n%s' % (i, clock(a), clock(b), line)
                       for i,(a,b,line) in enumerate(d['cues'],1)) + '\n'


def scale(w):
    return 'scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos,crop=%d:%d,setsar=1' % (
            w, w*5//12, w, w*5//12)


def mix(ep, d, dest, bed):
    args = []
    for s in d['stems']:
        if not bed or s['role']=='bed':
            args.extend(['-i', local(ep, s['file'])])
    ff(*args, '-af' if len(args)==2 else '-filter_complex',
       'amix=inputs=%d:normalize=0,alimiter=limit=0.94:level=0:latency=1' % (len(args)//2),
       '-c:a','pcm_s16le',dest)


def hashes(path):
    csv = ff('-i',path,'-map','0:v:0','-f','framehash','-hash','adler32','-').decode()
    return [row.split(',')[-1].strip() for row in csv.splitlines() if row and row[0]!='#']


def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1048576),b''):
            h.update(block)
    return h.hexdigest()


def verify(folder):
    d = read(folder/'edit.json')
    for mobile in (False,True):
        p = folder / ('mobile.mp4' if mobile else 'master.mp4')
        streams = probe(p)
        v = streams[0]
        w = min(1440,d['format']['width']) if mobile else d['format']['width']
        ensure((v['width'],v['height'],v['avg_frame_rate']) == (w,w*5//12,'24/1'), 'Video format')
        audio = [s for s in streams if s['codec_type']=='audio']
        ensure(len(audio) == (1 if mobile or not d['format']['voice'] else 2)
               and all(abs(float(s['duration'])-d['frames']/FPS) < 0.05 for s in audio), 'Audio duration or track count')
        ff('-i',p,'-map','0:a','-f','null','-')
        ensure(any(s['disposition']['attached_pic'] for s in streams)
               and ff('-i',p,'-map','0:v:1','-c','copy','-f','image2pipe','-')==(folder/'cover.jpg').read_bytes(), 'Cover attachment')
        if d['cues'] and not mobile:
            ensure(ff('-i',p,'-map','0:s','-f','srt','-').decode().strip()==subtitles(d).strip(),'Subtitle round trip')
        frames = hashes(p)
        ensure(len(frames)==d['frames'] and frames.count(frames[0])==1,'Frame count or duplicate cover')
        ensure(hashlib.sha256(''.join(frames).encode()).hexdigest()==d['picture_hash'][p.name], 'Picture changed')
        print(p.name,len(frames),'decoded frames,',len(audio),'audio tracks')
    if (folder/'checksums.json').exists():
        for name,h in read(folder/'checksums.json').items():
            ensure(digest(local(folder,name))==h,'File changed: '+name)
    if d['review_only']:
        print('Review only:', *d['review_only'])


def build(ep, out, font, family):
    from board import board
    d=check(ep)
    ensure(re.fullmatch('[a-zA-Z0-9_-]+',out) and not (ep/out).exists(),'Choose a fresh output name')
    with tempfile.TemporaryDirectory(dir=ep) as tmp:
        temp=Path(tmp)
        dest=temp/'deliver'
        dest.mkdir()
        w=d['format']['width']
        shutil.copyfile(local(ep,d['cover']),dest/'cover.jpg')
        edit=[dict(file=d['cover'],frames=1,label='Cover',role='cover',at=0)]+d['shots']
        parts=[]
        for i,s in enumerate(edit):
            p=local(ep,s['file'])
            still=p.suffix.lower() in IMAGES
            args=['-loop','1','-framerate','24'] if still else []
            part=temp/('p%04d.mp4'%i)
            vf='fps=24,trim=start_frame=%d,setpts=N/(24*TB),'%s.get('offset',0)+scale(w)
            ff(*args,'-i',p,'-map','0:v:0','-frames:v',s['frames'],'-vf',vf,'-an',
               '-pix_fmt','yuv420p','-c:v','libx264','-preset','fast','-crf','16','-bf','0',part)
            ensure(int(probe(part)[0].get('nb_frames',0))==s['frames'],'Short shot: '+s['label'])
            parts.append('file '+part.name)
        (temp/'cuts.txt').write_text('\n'.join(parts)+'\n')
        pic=temp/'picture.mp4'
        ff('-f','concat','-safe','1','-i',temp/'cuts.txt','-c','copy','-bsf:v','setts=pts=N*512:dts=N*512:duration=512',
           '-video_track_timescale','12288',pic)
        mix(ep,d,temp/'full.wav',False)
        if d['format']['voice']:
            mix(ep,d,temp/'bed.wav',True)
        if d['cues']:
            (dest/'lines.srt').write_text(subtitles(d),encoding='utf8')
        d['picture_hash']={}
        for mobile in (False,True):
            name='mobile.mp4' if mobile else 'master.mp4'
            movie=pic
            if mobile:
                movie=temp/'small.mp4'
                vf=scale(min(w,1440))
                if d['cues']:
                    ensure(re.fullmatch(r'[\w .-]+',family), 'Use a plain subtitle font family name')
                    fonts=temp/'fonts'
                    fonts.mkdir()
                    shutil.copyfile(font,fonts/('type'+font.suffix))
                    vf+=",subtitles=deliver/lines.srt:fontsdir=fonts:force_style='FontName="+family+",FontSize=17,Outline=1.1,Shadow=0,MarginV=18'"
                ff('-i',pic,'-vf',vf,'-pix_fmt','yuv420p','-c:v','libx264','-crf','17','-preset','fast',movie,cwd=temp)
            inputs=['-i',movie,'-i',dest/'cover.jpg','-i',temp/'full.wav']
            maps=['-map','0:v','-map','2:a']
            if not mobile and d['format']['voice']:
                inputs+=['-i',temp/'bed.wav']
                maps+=['-map','3:a','-metadata:s:a:1','title=Music and effects']
            if not mobile and d['cues']:
                maps+=['-map',str(len(inputs)//2)+':s','-c:s','mov_text']
                inputs+=['-i',dest/'lines.srt']
            ff(*inputs,*maps,'-map','1:v','-c:v','copy','-c:a','aac','-b:a','224k',
               '-disposition:v:1','attached_pic','-metadata','title='+d['story']['title'],
               '-movflags','+faststart',dest/name)
            d['picture_hash'][name]=hashlib.sha256(''.join(hashes(movie)).encode()).hexdigest()
        write(dest/'edit.json',d)
        verify(dest)
        board(dest,d,edit,font)
        write(dest/'checksums.json',{p.name:digest(p) for p in dest.iterdir()})
        dest.rename(ep/out)
        print(ep/out)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    cmds=parser.add_subparsers(dest='cmd',required=True)
    for name in ('new','check','build','verify'):
        sub=cmds.add_parser(name)
        sub.add_argument('folder',type=Path)
        if name=='new':
            sub.add_argument('subject')
        if name=='build':
            sub.add_argument('--out',default='cut01')
            sub.add_argument('--font',type=Path,required=True)
            sub.add_argument('--family',default='Noto Sans CJK SC')
    a=parser.parse_args()
    p=a.folder.resolve()
    if a.cmd=='new':
        new(p,a.subject)
    elif a.cmd=='check':
        d=check(p)
        print(d['frames'],'frames;',len(d['shots']),'shots; review only:',d['review_only'])
    elif a.cmd=='build':
        build(p,a.out,a.font.resolve(),a.family)
    else:
        verify(p)


if __name__=='__main__':
    try:
        main()
    except (KeyError, ValueError, TypeError, OSError, sp.CalledProcessError, wave.Error) as exc:
        sys.exit('film-series: '+str(exc))
