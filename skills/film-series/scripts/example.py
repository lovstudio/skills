"""Re-cut the supplied fictional, music-only short. No account required."""
from pathlib import Path
import argparse
import json
import shutil
import series

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--font',type=Path,required=True)
    parser.add_argument('--family',default='Noto Sans CJK SC')
    a=parser.parse_args()
    folder=a.root.resolve()
    folder.mkdir(parents=True,exist_ok=False)
    series.write(folder/'series.json',dict(series.DEFAULTS,width=960,voice=False))
    ep=series.new(folder,'虚构灯塔')
    src=Path(__file__).resolve().parents[1]/'assets'/'echo.mp4'
    clip=ep/'media'/'source.mp4'
    shutil.copyfile(src,clip)
    series.ff('-i',clip,'-map','0:v:0','-frames:v','1','-q:v','1',ep/'media'/'cover.jpg')
    series.ff('-i',clip,'-map','0:a:0','-ac','2','-ar','48000','-t','25','-c:a','pcm_s16le',ep/'media'/'fx.wav')
    d=series.read(ep/'episode.json')
    d['story']=dict(title='回音',observer='女儿',action='陪父亲值夜班',
                    signature='远船闪光',sound='一长一短的汽笛',ending='灯亮了，海上有了回应')
    d['audition']='无旁白练习，字幕承载对白。留出两声汽笛。'
    d['stems']=[dict(file='media/fx.wav',role='bed',label='海与音乐')]
    d['credits']={'media/'+f:dict(source='Echo / Film Series',basis='MIT',use='licensed')
                  for f in ('fx.wav','cover.jpg','source.mp4')}
    d['cues']=[[18,74,'我爸以前在岛上守灯。'],[89,134,'我问他，海上那么黑，'],
               [134,190,'怎么知道船看见了呢？'],[206,267,'后来，我跟他上了一回夜班。'],
               [287,309,'你听。'],[409,463,'那是船在说，看见了。']]
    for start,end,label,role in [(1,84,'点灯','intro'),(84,198,'海面','place'),
        (198,282,'透镜','detail'),(282,402,'一长一短','action'),
        (402,504,'回望','return'),(504,600,'片尾','credit')]:
        d['shots'].append(dict(file='media/source.mp4',offset=start,frames=end-start,label=label,role=role))
    (ep/'episode.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
    series.build(ep,'cut01',a.font.resolve(),a.family)


if __name__=='__main__':
    main()
