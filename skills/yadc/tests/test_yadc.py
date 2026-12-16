import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import urllib.error

CLI = Path(__file__).resolve().parents[1]/'scripts/yadc.py'


class Panel(unittest.TestCase):
    def cli(self,*args):
        return subprocess.check_output([sys.executable,CLI,*args],env=self.env,text=True).strip()

    def post(self,action,origin=None,**fields):
        fields.setdefault('generation',1)
        request=urllib.request.Request(self.url+'api',json.dumps(dict(action=action,**fields)).encode(),
                {'Origin':origin or self.url[:-1],'X-YADC':'1','Content-Type':'application/json'})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request,timeout=20) as r:
            return json.load(r)

    def ready(self,old=0):
        for _ in range(70):
            state=self.post('status')
            if state['ready'] and not state['busy'] and state['version']>old:
                return self.post('page')
            time.sleep(.15)
        self.fail('timed out')

    def test_panel(self):
        with tempfile.TemporaryDirectory() as t:
            base=Path(t).resolve()
            self.env=dict(os.environ,YADC_STATE_DIR=str(base/'state'))
            root=base/'sample'
            for name,n in [('Collection/Keep',220000),('Collection/Small',8000),('Prints',96000)]:
                folder=root/name
                folder.mkdir(parents=True)
                (folder/'sheet').write_bytes(b'x'*n)
            (root/'cycle').symlink_to(root)
            os.link(root/'Prints/sheet',root/'duplicate')
            with (root/'sparse').open('wb') as f: f.truncate(2_000_000_000)
            self.url=self.cli('start','--root',root)
            try:
                self.assertEqual(self.url,self.cli('start'))
                with self.assertRaises(urllib.error.HTTPError) as blocked:
                    self.post('status',origin='https://example.org')
                self.assertEqual(blocked.exception.code,403)
                p=self.ready()
                self.assertEqual(p['rootSize']['logical'],2_000_324_000)
                self.assertLess(p['rootSize']['disk'],1_000_000)
                self.assertEqual(p['rootSize']['errors'],0)
                self.assertEqual(Path(self.post('page',logical=True)['rows'][0]['path']).name,'sparse')
                self.assertEqual(self.post('page',scope='all')['count'],4)
                def flat(*branches):
                    view=self.post('page',scope='open',foldersOnly=True,logical=True,
                                   opened=[str(root/b) for b in branches])
                    self.assertTrue(all(r['folder'] for r in view['rows']))
                    return [str(Path(r['path']).relative_to(root)) for r in view['rows']]
                self.assertEqual(flat(),['Collection','Prints'])
                self.assertEqual(set(flat('Collection')),{'Collection/Keep','Collection/Small','Prints'})
                self.assertEqual(flat('Collection','Collection/Small'),flat('Collection'))
                targets=[str(root/p) for p in ('Collection/Small','Prints')]
                for _ in range(2):
                    self.post('mark',paths=targets,enabled=True)
                self.assertEqual(self.post('page',scope='marked')['count'],2)
                self.post('mark',paths=targets,enabled=False)
                with self.assertRaises(urllib.error.HTTPError):
                    self.post('skip',paths=targets+[str(base)],enabled=True)
                self.assertEqual(self.post('page',scope='skipped')['count'],0)
                self.post('skip',paths=targets,enabled=True)
                self.assertEqual(flat('Collection'),['Collection/Keep'])
                ctx=self.post('context')
                preview=self.post('page',preview=True,path=str(root/'Prints'))
                self.assertEqual(Path(preview['rows'][0]['path']).name,'sheet')
                self.assertEqual(ctx,self.post('context'))
                self.post('skip',paths=targets,enabled=False)
                # A preview is a separate list. Its query and ordering must not
                # replace the host position, even after bulk actions in the dialog.
                def contents(**options):
                    return self.post('page',preview=True,path=str(root/'Collection'),**options)
                parent_page=self.post('page',scope='open',foldersOnly=True,opened=[])
                ctx=self.post('context')
                children=[r['path'] for r in contents(logical=True)['rows']]
                self.assertEqual(children,[str(root/'Collection'/x) for x in ('Keep','Small')])
                self.assertEqual(contents(query='Small')['count'],1)
                self.assertEqual(contents(limit=1)['count'],2)
                self.post('mark',paths=children,enabled=True)
                self.assertEqual(set(contents()['review']['marked']),set(children))
                self.post('mark',paths=children,enabled=False)
                self.post('skip',paths=children,enabled=True)
                skipped=contents()
                self.assertEqual(set(skipped['review']['skipped']),set(children))
                self.assertEqual([r['path'] for r in skipped['rows']],children)
                self.assertEqual(self.post('context'),ctx)
                self.assertEqual(self.post('page',scope='open',foldersOnly=True)['here']['ranked']['logical'],
                                 parent_page['here']['ranked']['logical']-228000)
                self.post('skip',paths=children,enabled=False)
                self.assertEqual(contents()['review']['skipped'],[])
                self.post('refresh')
                self.assertEqual(flat(),['Collection','Prints'])
                self.ready(p['version'])
                self.post('mark',path=str(root/'Collection'))
                self.post('skip',path=str(root/'Collection/Keep'))
                self.assertEqual(self.post('page')['plan'],[])
                opened=self.post('page',scope='open',opened=[str(root/'Collection')])
                self.assertIn(str(root/'Collection/Small'),[x['path'] for x in opened['rows']])
                self.assertNotIn('Collection/Keep',flat('Collection'))
                self.assertEqual(opened['here']['ranked']['logical'],2_000_104_000)
                self.assertEqual(self.post('page',scope='skipped')['count'],1)
                self.post('skip',path=str(root/'Collection/Keep'))
                self.post('mark',path=str(root/'Collection'))
                self.post('mark',path=str(root/'Collection/Small'))
                self.assertEqual(len(self.post('page')['plan']),1)
                self.post('record')
                before=self.post('page')
                self.assertEqual(len(before['history']),1)
                (root/'Collection/Keep/sheet').unlink()
                after=self.ready(before['version'])
                self.assertEqual(after['rootSize']['logical'],2_000_104_000)
                self.assertLess(after['foldersRead'],5)
                (root/'duplicate').unlink()
                moved=self.ready(after['version'])
                self.assertEqual(moved['rootSize']['logical'],after['rootSize']['logical'])
                self.assertEqual(next(r for r in moved['rows'] if r['path']==str(root/'Prints'))['size']['logical'],96_000)
                os.link(root/'Prints/sheet',root/'duplicate')
                self.post('page',path=str(root/'Prints'))
                self.assertEqual(json.loads(self.cli('context'))['here']['path'],str(root/'Prints'))
                with self.assertRaises(urllib.error.HTTPError):
                    self.post('page',path=str(base))
                self.post('home')
                self.post('select',path=str(root))
                self.assertEqual(len(json.loads(self.cli('scan','--root',root))['top']),4)
                self.assertTrue(json.loads(self.cli('inspect','--root',root,'--threshold','100000'))['low'])
                self.assertEqual(len(self.post('page',generation=3)['review']['marked']),2)
            finally:
                self.cli('stop')


if __name__=='__main__':
    unittest.main()
