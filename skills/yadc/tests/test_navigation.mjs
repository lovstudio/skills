import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'

const app=readFileSync(new URL('../assets/app.js',import.meta.url),'utf8')

// Run the shipped event handlers with an in-memory browser history and API.
async function panel(){
  const elements={},events={},entries=[],calls=[]
  const timers=new Map()
  let index=-1,root='/sample',generation=1
  const location=new URL('http://127.0.0.1/')
  const history={
    get state(){return entries[index]?.state},
    replaceState(state,_,url){
      if(index<0)index=0
      entries[index]={state,url}
      location.href=new URL(url,location)
    },
    pushState(...args){entries.splice(++index);this.replaceState(...args)},
    go(step){
      if(!entries[index+step])return
      index+=step
      location.href=new URL(entries[index].url,location)
      return events.popstate({state:this.state})
    }
  }
  const document={
    getElementById:id=>elements[id]??={close(){},setAttribute(){}},
    addEventListener(){},querySelectorAll:()=>[]
  }
  const window={
    scrollY:0,scrollTo(_,y){this.scrollY=y},
    addEventListener(key,fn){events[key]=fn}
  }
  const fetch=async (_,options)=>{
    const body=JSON.parse(options.body)
    calls.push(body)
    if(body.action==='home'){root=null;generation++}
    if(body.action==='select'){root=body.path==='~'?'/sample':body.path;generation++}
    return {ok:true,json:async()=>({root,generation,ready:1,version:1,capacity:100,free:30})}
  }
  const context=vm.createContext({document,window,history,location,fetch,
    crypto:{randomUUID:()=>'session'},setTimeout(fn,ms){timers.set(fn,ms);return fn},clearTimeout(fn){timers.delete(fn)}})
  const run=code=>vm.runInContext(code,context)
  run(app)
  run('render=()=>{}')
  await new Promise(resolve=>setImmediate(resolve))
  assert.equal(run('position'),0)
  return {run,entries,calls,go:step=>history.go(step),elements,timers}
}

test('back restores filters, order, page size and scroll without changing scans',async()=>{
  const {run,entries,calls,go,elements}=await panel()
  await run("mainList.query='private';mainList.logical=true;mainList.limit=300;window.scrollY=930;openDir('/sample/one')")
  await run("openDir('/sample/one/two')")
  await go(-1)
  assert.equal(run('path'),'/sample/one')
  await go(-1)
  assert.equal(run('path'),'/sample')
  assert.equal(run('mainList.query'),'private')
  assert.equal(run('mainList.logical'),true)
  assert.equal(run('mainList.limit'),300)
  assert.equal(run('window.scrollY'),930)
  assert.ok(elements.back.disabled)
  await go(1)
  await run("openDir('/sample/one/other')")
  assert.ok(elements.forward.disabled)
  assert.equal(entries.length,3)
  assert.doesNotMatch(JSON.stringify(entries),/sample|private/)
  assert.ok(calls.every(c=>['status','page'].includes(c.action)))
})

test('Global remembers expansions and folds independently of the path view',async()=>{
  const {run,go}=await panel()
  await run("openDir('/sample/nested')")
  await run('toggleGlobal(true)')
  for(const path of ['/sample/a','/sample/b','/sample/a/c']){
    await run(`openMainRow({path:'${path}',folder:true})`)
  }
  await run("foldBranch('/sample/a')")
  assert.equal(run("branches.join()"),'/sample/b')
  await go(-1)
  assert.equal(run("branches.join()"),'/sample/a,/sample/b,/sample/a/c')
  await go(-1)
  assert.equal(run("branches.join()"),'/sample/a,/sample/b')
  await go(1)
  assert.equal(run('branches.length'),3)
  await run('toggleGlobal(false)')
  assert.equal(run('path'),'/sample/nested')
  await go(-1)
  assert.equal(run('flat()'),true)
  assert.equal(run('location.hash'),'#global')
})

test('expanded parents use the ordinary path row and keep every control',async()=>{
  const {run}=await panel()
  await run('toggleGlobal(true)')
  run(`const size={disk:80,logical:200,errors:0}
    const row={path:'/sample/a',folder:true,hasChildren:true,ranked:size,size}
    Object.assign(mainList,{page:{root:'/sample',here:{path:'/sample'},rows:[row]},
      marked:new Set(),skipped:new Set(),ancestors:new Set()})
    branches=['/sample/b']`)
  const html=()=>run('mainList.rowHTML(row)')
  const closed=html()
  run("branches.push(row.path);row.expanded=true")
  const opened=html()
  assert.equal(opened.replace('item expanded','item').replace('aria-expanded="true"','aria-expanded="false"')
    .replace('收起 · ','展开 · '),closed)
  for(const control of ['class="rank"','class="bar"','data-enter','data-mark','data-menu']){
    assert.ok(opened.includes(control),control)
  }
  run('mainList.multi=true;mainList.selected.add(row.path)')
  assert.match(html(),/data-check[^>]+checked/)
  assert.match(html(),/item expanded chosen/)
})

test('Global indents by relative path depth even with hidden parents and mixed ranks',async()=>{
  const {run}=await panel()
  await run('toggleGlobal(true)')
  run(`const size={disk:42,logical:42,errors:0}
    const row={folder:true,hasChildren:true,ranked:size,size}
    const html=(p,list=mainList)=>list.rowHTML({...row,path:p})
    const preview=new PathList('previewList')
    for(const list of [mainList,preview])Object.assign(list,{
      page:{root:'/sample',here:{path:'/sample'},rows:[row]},
      marked:new Set(),skipped:new Set(),ancestors:new Set()})
    branches=['/sample/b','/sample/a','/sample/a/c'];showParents=false`)
  assert.doesNotMatch(run("html('/sample/b')"),/--depth/)
  assert.match(run("html('/sample/a/c/d')"),/--depth:2"/)
  assert.match(run("html('/sample/b/c')"),/--depth:1"/)
  assert.doesNotMatch(run("html('/sample/a/c/d',preview)"),/--depth/)
  run("scope='all'")
  assert.doesNotMatch(run("html('/sample/a/c/d')"),/--depth/)
})

test('a new expansion replaces the highlight and polling or history never restarts it',async()=>{
  const {run,go,timers}=await panel()
  const highlights=()=>[...timers].filter(([,ms])=>ms===4000).map(([fn])=>fn)
  await run('toggleGlobal(true)')
  await run("openMainRow({path:'/sample/a',folder:true})")
  assert.equal(run('mainList.highlightParent'),'/sample/a')
  const [first]=highlights()
  await run('load(true)')
  assert.deepEqual(highlights(),[first])
  await run("openMainRow({path:'/sample/a/c',folder:true})")
  assert.equal(run('mainList.highlightParent'),'/sample/a/c')
  assert.equal(highlights().length,1)
  assert.ok(!timers.has(first))
  highlights()[0]()
  assert.equal(run('mainList.highlightParent'),null)
  await run("openMainRow({path:'/sample/b',folder:true})")
  await go(-1)
  await go(1)
  assert.equal(run('mainList.highlightParent'),null)
  assert.deepEqual(highlights(),[])
  await run("openMainRow({path:'/sample/d',folder:true})")
  await run("foldBranch('/sample/d')")
  assert.deepEqual(highlights(),[])
})

test('parent visibility changes the Global query without adding navigation or refreshing the scan',async()=>{
  const {run,go,calls,elements}=await panel()
  await run('toggleGlobal(true)')
  await run("openMainRow({path:'/sample/a',folder:true})")
  assert.deepEqual(calls.at(-1).opened,['/sample/a'])
  assert.equal(calls.at(-1).showParents,true)
  const before=run('position')
  for(const checked of [false,true]){
    await elements.main.onchange({target:{id:'showParents',checked}})
    assert.equal(calls.at(-1).action,'page')
    assert.equal(calls.at(-1).showParents,checked)
    assert.deepEqual(calls.at(-1).opened,['/sample/a'])
    assert.equal(run('position'),before)
  }
  await run("openMainRow({path:'/sample/a',folder:true,expanded:true})")
  assert.deepEqual(calls.at(-1).opened,[])
  await go(-1)
  assert.deepEqual(calls.at(-1).opened,['/sample/a'])
  await run('toggleGlobal(false)')
  assert.equal(calls.at(-1).showParents,undefined)
})

test('two rapid browser back events across a root switch preserve the middle view',async()=>{
  const {run,go}=await panel()
  await run("openDir('/sample/one')")
  await run('select(null)')
  await Promise.all([go(-1),go(-1)])
  assert.equal(run('path'),'/sample')
  await go(1)
  assert.equal(run('path'),'/sample/one')
  await go(1)
  assert.equal(run('activeRoot'),null)
})

test('refreshes do not add visits and history stays bounded',async()=>{
  const {run,elements}=await panel()
  await run('load(true)')
  assert.equal(run('trail.length'),1)
  for(let i=0;i<60;i++)await run(`openDir('/sample/${i}')`)
  assert.equal(run('trail.length'),50)
  assert.equal(run('position'),49)
  assert.ok(elements.forward.disabled)
})
