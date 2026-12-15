import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import series


class Episode(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.p=self.make('陶坊')

    def make(self, name):
        with contextlib.redirect_stdout(io.StringIO()):
            p=series.new(self.root,name)
        self.d=series.read(p/'episode.json')
        self.d.update(story=dict(title='出窑',observer='学徒',action='取杯',signature='杯底刻字',
                      sound='杯口轻碰',ending='旧杯端来茶'),
                      shots=[dict(role='intro',label='火',frames=23,file='a.mov'),
                             dict(role='return',label='茶',frames=48,file='b.mov')],
                      stems=[dict(role='voice',file='v.wav',label='人声'),
                             dict(role='bed',file='b.wav',label='环境')],
                      cues=[[1,24,'凉了吗？']],audition='碰杯声在问句后。')
        self.p=p
        self.save()
        return p

    def save(self):
        (self.p/'episode.json').write_text(json.dumps(self.d))

    def reject(self, message):
        self.save()
        with self.assertRaisesRegex(ValueError,message):
            series.plan(self.p)

    def test_frames(self):
        d=series.plan(self.p)
        self.assertEqual((d['frames'],d['shots'][1]['at']),(72,24))
        self.assertEqual(series.clock(25),'00:00:01,042')

    def test_voice(self):
        self.d['stems']=self.d['stems'][1:]
        self.reject('Voice')

    def test_repeat(self):
        self.make('纸坊')
        self.d['story']['title']='拆封'
        self.d['story']['signature']='杯底，刻字！'
        self.reject('Repeated signature')
        self.d['story']['signature']='戳针'
        self.reject('Repeated ending')
        self.d['story']['ending']='纸上留下一个孔'
        self.save()
        self.assertEqual(len(series.read(self.p/'previous.json')),1)
        self.assertEqual(series.plan(self.p)['subject'],'纸坊')

    def test_overlap(self):
        self.d['cues'].append([23,26,'嗯'])
        self.reject('Invalid cue')

    def test_format(self):
        self.d['format']['intro']='B'
        self.reject('Explain format')
        self.d['exceptions']['intro']='本集由唱针声开场'
        self.save()
        series.plan(self.p)

    def test_local_inputs(self):
        with self.assertRaisesRegex(ValueError,'non-local'):
            series.local(self.p,'../series.json')

    def test_zero_length(self):
        self.d['shots'][0]['frames']=0
        self.reject('Invalid shot')

    def test_missing_rights(self):
        for f in ('a.mov','b.mov','v.wav','b.wav','media/cover.jpg'):
            (self.p/f).touch()
        with self.assertRaisesRegex(ValueError,'provenance'):
            series.check(self.p)


if __name__=='__main__':
    unittest.main()
