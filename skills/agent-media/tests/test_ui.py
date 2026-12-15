"""Gallery locale checks using only the built-in libraries of Python and Node."""

from html.parser import HTMLParser
from pathlib import Path
import shutil
import subprocess
import unittest


ASSETS = Path(__file__).resolve().parents[1] / "assets"


class Elements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class GalleryTests(unittest.TestCase):
    def test_localized_options_keep_their_values(self):
        markup = (ASSETS / "index.html").read_text(encoding="utf-8")
        elements = Elements()
        elements.feed(markup)
        ids = [a["id"] for _, a in elements.tags if "id" in a]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue({"language", "agent", "kind", "sort", "grid", "review", "trash"} <= set(ids))
        for tag, attrs in elements.tags:
            if tag == "option" and "data-zh" in attrs:
                self.assertIn("value", attrs)
            if attrs.get("id") == "review":
                self.assertIn("hidden", attrs)

    @unittest.skipUnless(shutil.which("node"), "Requires Node for JavaScript checks")
    def test_switch_language_in_place(self):
        # Run the actual script in a minimal DOM. Do not contact a live file server.
        subprocess.run(
            ["node", "-e", """
const assert = require('node:assert/strict');
const vm = require('node:vm');
const script = require('node:fs').readFileSync('gallery.js', 'utf8');
const events = {}, elements = new Map();
const title = {dataset:{zh:'Agent 空间管家'}, textContent:'Agent Storage Butler'};
const document = {
 documentElement:{},
 getElementById(id) {
  if (!elements.has(id)) elements.set(id,{dataset:{}, setAttribute(){}});
  return elements.get(id);
 },
 querySelectorAll(selector) { return selector==='[data-zh]' ? [title] : []; }
};
const requests = [];
const env = {document, URLSearchParams, location:{hash:'#lang=en'}, navigator:{language:'zh-CN'},
 window:{addEventListener(key,fn){ events[key]=fn; }},
 fetch(path){ requests.push(path); return new Promise(()=>{}); }
};
vm.runInNewContext(script,env);
assert.equal(document.title,'Agent Storage Butler');
assert.equal(title.textContent,document.title);
assert.equal(env.language('', 'zh-Hant'), 'zh');
assert.equal(env.language('#lang=other', 'es'), 'en');
const session = {source:'session', name:'会话图片 · 001'};
const original = {...session, source:'workspace'};
env.session = session;
env.original = original;
assert.equal(vm.runInNewContext('fileName(session)',env),'Session image · 001');
assert.equal(vm.runInNewContext('fileName(original)',env),original.name);
assert.equal(vm.runInNewContext("label('会话只读')",env),'Read-only session');
elements.get('language').onclick();
assert.equal(env.location.hash,'lang=zh');
env.location.hash = '#lang=zh';
events.hashchange();
assert.equal(title.textContent,'Agent 空间管家');
assert.equal(vm.runInNewContext('fileName(session)',env),session.name);
env.location.hash = '#lang=en';
events.hashchange();
assert.equal(title.textContent,'Agent Storage Butler');
assert.deepEqual(requests,['index']);
// A session thumbnail must not increase the workspace byte total.
for(const id of ['agent','source','kind','min','sort','query']){
 const input=elements.get(id);
 input.classList={toggle(){}};
 input.value='';
}
document.createElement=()=>({});
const summary=elements.get('count');
summary.replaceChildren=()=>{summary.parts=[]};
summary.append=(...parts)=>summary.parts.push(...parts.map(p=>p.textContent));
env.render=()=>{};
vm.runInNewContext("library={items:[{source:'workspace',size:2e9},{source:'session',size:1e9}]}; filter()",env);
assert.deepEqual(summary.parts,['Workspace · 1 file','2.00 GB','1 session image']);
elements.get('source').value='session';
env.filter();
assert.deepEqual(summary.parts,['1 session image']);
"""],
            cwd=ASSETS,
            check=True,
        )
