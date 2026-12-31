import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'

const app=readFileSync(new URL('../assets/app.js',import.meta.url),'utf8')

// Run the shipped event handlers with an in-memory browser history and API.
async function panel(){
  const elements={},events={},entries=[],calls=[]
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
    crypto:{randomUUID:()=>'session'},setTimeout(){},clearTimeout(){}})
  const run=code=>vm.runInContext(code,context)
  run(app)
  run('render=()=>{}')
  await new Promise(resolve=>setImmediate(resolve))
  assert.equal(run('position'),0)
  return {run,entries,calls,go:step=>history.go(step),elements}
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
  assert.equal(run("branchPaths().join()"),'/sample/b')
  await go(-1)
  assert.equal(run("branchPaths().join()"),'/sample/a,/sample/b,/sample/a/c')
  await go(-1)
  assert.equal(run("branchPaths().join()"),'/sample/a,/sample/b')
  await go(1)
  assert.equal(run('branches.length'),3)
  await run('toggleGlobal(false)')
  assert.equal(run('path'),'/sample/nested')
  await go(-1)
  assert.equal(run('flat()'),true)
  assert.equal(run('location.hash'),'#global')
})

test('parent markers preserve real ranks, raw page data and the paths sent to the engine',async()=>{
  const {run,calls}=await panel()
  await run('toggleGlobal(true)')
  await run("openMainRow({path:'/sample/a',folder:true,ranked:{disk:80,logical:200}})")
  await run("openMainRow({path:'/sample/a/b',folder:true,ranked:{disk:60,logical:60}})")
  assert.deepEqual(calls.at(-1).opened,['/sample/a','/sample/a/b'])
  run(`const page={root:'/sample',review:{skipped:[]},rows:[
    {path:'/sample/other',ranked:{disk:100,logical:100}},
    {path:'/sample/a/b/c',ranked:{disk:60,logical:60}}
  ]}`)
  assert.equal(run("withParents(page,false,'').map(r=>name(r.path)).join()"),'other,a,b,c')
  assert.equal(run("withParents(page,true,'').map(r=>name(r.path)).join()"),'a,other,b,c')
  assert.equal(run("withParents(page,true,'').filter(r=>!r.expanded).every((r,i)=>r===page.rows[i])"),true)
  assert.equal(run('page.rows.length'),2)
  assert.equal(run('showParents'),true)
})

test('filtering, skipped branches and folders that become leaves do not produce stray markers',async()=>{
  const {run}=await panel()
  run(`branches=[{path:'/sample/a'},{path:'/sample/a/b'},{path:'/sample/x'}]
    const page={root:'/sample',review:{skipped:[]},rows:[{path:'/sample/a/b/c',ranked:{disk:2}}]}`)
  assert.equal(run("withParents(page,false,'c').map(r=>name(r.path)).join()"),'a,b,c')
  run("page.review.skipped=['/sample/a']; page.rows=[{path:'/sample/x',ranked:{disk:1}}]")
  assert.equal(run("withParents(page,false,'').length"),1)
  run("page.rows=[]")
  assert.equal(run("withParents(page,false,'missing').length"),0)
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
