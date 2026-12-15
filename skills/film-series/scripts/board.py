"""Print the actual edit, with timestamps and dialogue, six panels per page."""
from io import BytesIO
import subprocess as sp
from PIL import Image, ImageDraw, ImageFont


def board(dest, d, edit, font):
    pages=[]
    title,body,mini=[ImageFont.truetype(str(font),n) for n in (52,29,23)]
    for i,s in enumerate(edit):
        j=i%6
        if not j:
            page=Image.new('RGB',(1800,1710),'#f7f5ed')
            pages.append(page)
            g=ImageDraw.Draw(page)
            g.text((72,52),d['story']['title'][:22],fill='#14262f',font=title)
            g.text((1728,76),'24 FPS    /    %04d F    /    %02d'%(d['frames'],len(pages)),
                   fill='#316668',font=mini,anchor='ra')
            g.line((72,146,1728,146),fill='#284447',width=2)
        x,y=72+844*(j%2),184+491*(j//2)
        a,b=s['at'],s['at']+s['frames']
        t=(a+(s['frames']-1)//2)/24
        raw=sp.check_output(['ffmpeg','-v','error','-ss','%.7f'%t,'-i',str(dest/'master.mp4'),
             '-map','0:v:0','-frames:v','1','-vf','scale=804:335','-f','image2pipe','-c:v','png','-'])
        page.paste(Image.open(BytesIO(raw)),(x,y))
        g.text((x,y+350),'%02d    %s'%(i+1,s['label'][:17]),font=body,fill='#162937')
        g.text((x+804,y+357),'%04d–%04d'%(a,b-1),font=mini,fill='#347777',anchor='ra')
        line='  '.join(v for start,end,v in d['cues'] if start<b and end>a)
        g.text((x,y+402),line[:31]+('…' if len(line)>31 else ''),font=mini,fill='#395055')
    pages[0].save(dest/'storyboard.pdf',save_all=True,append_images=pages[1:],resolution=150,quality=93)
