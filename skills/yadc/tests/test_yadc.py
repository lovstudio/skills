import json
import os
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import urllib.request
import urllib.error

CLI = Path(__file__).resolve().parents[1]/'scripts/yadc.py'
sys.path.insert(0, str(CLI.parent))
import yadc


class Panel(unittest.TestCase):
    def test_finder(self):
        with tempfile.TemporaryDirectory() as t, patch('yadc.subprocess.run') as run:
            root=Path(t).resolve()
            base=root/'sample'
            folder=base/'资料 & 100% "test"'
            folder.mkdir(parents=True)
            file=folder/'do not run.command'
            file.touch()
            app=base/'Example.app'
            app.mkdir()
            (base/'link').symlink_to(root)
            session=yadc.Session(None)
            session.worker=Mock(root=str(base))
            def show(path, generation=0):
                return session.action(dict(action='finder',path=str(path),generation=generation))
            for path in (base,folder):
                self.assertFalse(show(path)['revealed'])
                self.assertEqual(run.call_args.args[0],['/usr/bin/open','-b','com.apple.finder',str(path)])
            for path in (file,app):
                self.assertTrue(show(path)['revealed'])
                self.assertEqual(run.call_args.args[0],['/usr/bin/open','-R',str(path)])
            run.reset_mock()
            for path in (root,base/'..',base/'missing',base/'link'/'sample',base/'link','relative','file:///tmp'):
                with self.assertRaises(ValueError):
                    show(path)
            with self.assertRaises(ValueError):
                show(folder,1)
            run.assert_not_called()
            session.worker.call.assert_not_called()
            self.assertIsNone(session.current)
            run.side_effect=subprocess.TimeoutExpired('open',5)
            with self.assertRaisesRegex(ValueError,'Finder'):
                show(folder)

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

    def settled(self):
        for _ in range(200):
            state=self.post('status')
            if state.get('ready') and not state['busy']:
                self.assertNotIn('indexing',state)
                self.assertEqual(state['partial'],0)
                return state
            time.sleep(.1)
        self.fail('index did not settle')

    def test_persistent_index(self):
        with tempfile.TemporaryDirectory() as t:
            base=Path(t).resolve()
            state=base/'state'
            self.env=dict(os.environ,YADC_STATE_DIR=str(state))
            root=base/'sample'
            for i in range(25):
                d=root/str(i)/'子目录'
                d.mkdir(parents=True)
                (d/'one').write_bytes(b'a'*(300+i))
            os.link(root/'0/子目录/one',root/'duplicate')
            (root/'cycle').symlink_to(root)
            def run():
                self.url=self.cli('start','--root',root)
                try:
                    s=self.settled()
                    return s,self.post('page',scope='all')
                finally:
                    self.cli('stop')
            first,before=run()
            self.assertEqual(first['cache']['state'],'full')
            self.assertEqual(first['cache']['reason'],'first')
            db=state/'index.sqlite'
            self.assertLess(db.stat().st_size,32*1024*1024)
            self.assertEqual(db.stat().st_mode & 0o777,0o600)
            warm,unchanged=run()
            self.assertEqual(warm['cache']['state'],'restored')
            self.assertEqual(before['rootSize'],unchanged['rootSize'])
            (root/'0/子目录/one').unlink()
            (root/'1/子目录/one').write_bytes(b'b'*9090)
            (root/'2').rename(root/'改名')
            (root/'new/deep').mkdir(parents=True)
            (root/'new/deep/two').write_bytes(b'c'*900)
            (root/'3/子目录/one').unlink()
            (root/'3/子目录').rmdir()
            self.url=self.cli('start','--root',root)
            try:
                restored=self.settled()
                self.assertEqual(restored['cache']['state'],'restored')
                self.assertTrue(restored['cache']['bytes']>0)
                changed=self.post('page',scope='all')
                self.assertNotEqual(changed['rootSize'],before['rootSize'])
                self.post('refresh')
                full=self.settled()
                self.assertEqual(full['cache']['reason'],'manual')
                current=self.post('page',scope='all')
                self.assertEqual(changed['rootSize'],current['rootSize'])
                self.assertEqual(changed['rows'],current['rows'])
            finally:
                self.cli('stop')
            with sqlite3.connect(db) as con:
                con.execute("UPDATE snapshots SET payload=zeroblob(length(payload))")
            recovered,p=run()
            self.assertEqual(recovered['cache']['reason'],'invalid')
            self.assertEqual(current['rootSize'],p['rootSize'])
            self.assertEqual(run()[0]['cache']['state'],'restored')
            root.rename(base/'old')
            root.mkdir()
            replaced,p=run()
            self.assertEqual(replaced['cache']['reason'],'changed')
            self.assertEqual(p['rootSize']['files'],0)

    def test_checkpoint_budget(self):
        with tempfile.TemporaryDirectory() as t:
            base=Path(t).resolve()
            self.env=dict(os.environ,YADC_STATE_DIR=str(base/'state'))
            db=base/'state/index.sqlite'
            self.url=self.cli('start')
            try:
                def visit(i):
                    root=base/str(i)
                    root.mkdir()
                    self.post('select',path=str(root))
                    status=self.settled()
                    self.assertGreater(status['cache']['bytes'],0)
                visit(0)
                with sqlite3.connect(db) as con:
                    for i in range(1,10):
                        visit(i)
                    self.assertEqual(con.execute('SELECT COUNT(*) FROM snapshots').fetchone()[0],8)
                    con.execute("DELETE FROM snapshots")
                    con.execute("INSERT INTO snapshots(root,payload) VALUES('large',zeroblob(31457280))")
                    con.commit()
                    self.assertGreater(db.stat().st_size,30*1024*1024)
                    self.assertLessEqual(db.stat().st_size,32*1024*1024)
                    visit(10)
                    self.assertEqual(con.execute('SELECT COUNT(*) FROM snapshots').fetchone()[0],1)
                    self.assertLess(db.stat().st_size,65536)
            finally:
                self.cli('stop')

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
                with self.assertRaises(urllib.error.HTTPError) as blocked:
                    self.post('finder',origin='https://example.org',path=str(root))
                self.assertEqual(blocked.exception.code,403)
                with self.assertRaises(urllib.error.HTTPError) as outside:
                    self.post('finder',path=str(base))
                self.assertEqual(outside.exception.code,400)
                p=self.ready()
                status=self.post('status')
                self.assertEqual(status['progress'],5)
                self.assertNotIn('indexing',status)
                self.assertEqual(p['history'],[])
                counts=list((base/'state').glob('folders-*.json'))
                self.assertEqual([json.loads(f.read_text()) for f in counts],[5])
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
                def expanded(**params):
                    return self.post('page',scope='open',foldersOnly=True,showParents=True,logical=True,
                                     opened=[str(root/'Collection')],**params)
                parent_path=str(root/'Collection')
                parent_row=next(r for r in self.post('page',logical=True)['rows'] if r['path']==parent_path)
                visible=expanded()
                self.assertEqual(visible['count'],4)
                self.assertEqual(visible['rows'][0],dict(parent_row,expanded=True))
                self.assertEqual([x['path'] for x in visible['rows'][1:]],
                                 [str(root/p) for p in flat('Collection')])
                self.assertEqual(visible['rootSize'],p['rootSize'])
                self.assertEqual(expanded(limit=1)['rows'],visible['rows'][:1])
                self.assertEqual(expanded(query='Small')['count'],1)
                self.assertTrue(self.post('context')['current']['showParents'])
                self.post('mark',paths=[parent_path,str(root/'Collection/Keep')],enabled=True)
                self.assertEqual(expanded()['planBytes'],parent_row['size']['disk'])
                self.post('mark',paths=[parent_path,str(root/'Collection/Keep')],enabled=False)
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
                self.assertEqual(expanded()['rows'][0]['ranked']['logical'],220000)
                self.assertEqual(expanded()['rows'][0]['size']['logical'],228000)
                self.post('skip',path=parent_path,enabled=True)
                self.assertEqual(expanded()['count'],0)
                self.post('skip',path=parent_path,enabled=False)
                self.post('skip',paths=targets,enabled=True)
                flat('Collection')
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
                rescan=self.post('refresh')
                self.assertEqual((rescan['ready'],rescan['busy'],rescan['partial']),(1,1,0))
                self.assertEqual(rescan['progress'],0)
                scan=rescan['indexing']
                self.assertEqual(scan['directory'],str(root))
                self.assertEqual(scan['previousFolders'],5)
                self.assertEqual(scan['estimatedPercent'],0)
                self.assertNotIn('remainingSeconds',scan)
                self.assertEqual(flat(),['Collection','Prints'])
                self.ready(rescan['version'])
                self.assertNotIn('indexing',self.post('status'))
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
                self.assertEqual(self.post('status')['progress'],5)
                self.assertEqual(json.loads(counts[0].read_text()),5)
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
                reopened=self.settled()
                self.assertEqual(reopened['cache']['state'],'restored')
                self.assertEqual(reopened['progress'],5)
                self.assertEqual(len(json.loads(self.cli('scan','--root',root))['top']),4)
                self.assertTrue(json.loads(self.cli('inspect','--root',root,'--threshold','100000'))['low'])
                self.assertEqual(len(self.post('page',generation=3)['review']['marked']),2)
                self.post('select',path=str(root/'Prints'))
                other=self.settled()
                self.assertEqual(other['cache']['reason'],'first')
                self.assertEqual(other['progress'],1)
            finally:
                self.cli('stop')


if __name__=='__main__':
    unittest.main()
