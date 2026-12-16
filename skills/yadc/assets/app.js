'use strict'
const $ = id => document.getElementById(id)
const esc = text => String(text).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const icons = {
  home:'M3 10 12 3l9 7v11h-7v-7h-4v7H3Z',
  disk:'M3 13 6 4h12l3 9m-18 0h18v7H3zM6 16h2m3 0h1',
  apps:'M3 3h7v7H3zm11 0h7v7h-7zM3 14h7v7H3zm11 0h7v7h-7z',
  folder:'M2 6a2 2 0 0 1 2-2h5l3 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2zM2 10h20',
  file:'M5 3h9l5 5v13H5zM14 3v6h5',right:'m9 6 6 6-6 6',back:'m10 5-7 7 7 7M3 12h18',
  mark:'M6 3h12v18l-6-4-6 4z',skip:'M3 3l18 18M10 5c5-1 9 2 12 7l-3 4M6 6l-4 6q6 9 14 6M10 10a3 3 0 0 0 4 4',
  undo:'M8 4 3 9l5 5M4 9h10a6 6 0 0 1 0 12h-4',refresh:'M21 10a9 9 0 1 0-3 9M21 4v6h-6',
  clock:'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 7v5l4 2'
}
const icon = key => '<svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" fill="none"><path d="'+icons[key]+'"/></svg>'
$('refresh').innerHTML=icon('refresh')
const bytes = n => {
  let i=0
  while(Math.abs(n)>=1000 && i<5){n/=1000;i++}
  return n.toFixed(i?2:0)+' '+['B','KB','MB','GB','TB','PB'][i]
}
const name = p => p.split('/').pop() || '/'
const aliases = new Map([['com.tencent.xinwechat','微信 · WeChat'],['com.docker.docker','Docker'],['dirs_cleaner','历史临时目录 · dirs_cleaner']])
const title = p => aliases.get(name(p).toLowerCase()) || name(p)
const parent = p => p.slice(0,p.lastIndexOf('/')) || '/'
const metric = size => logical?size.logical:size.disk
const pair=(key,value)=>'<div class="pair"><span>'+esc(key)+'</span><b>'+esc(value)+'</b></div>'
const bar = (value,total,cls='bar')=>'<div class="'+cls+'"><span style="width:'+Math.max(0,Math.min(100,100*value/Math.max(1,total)))+'%"></span></div>'
let gen=-1, data=null, path='', scope='level', logical=false, opened=[], query='', limit=100, ticket=0, toastTimer, timer, polling=false, scanning=false
const rootData='/System/Volumes/Data'
async function api(action,args={}){
  const res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-YADC':'1'},body:JSON.stringify({action,generation:gen,...args})})
  const result=await res.json()
  if(!res.ok)throw new Error(result.error||'无法读取，请刷新页面')
  return result
}
function toast(message){
  $('toast').textContent=message
  $('toast').hidden=false
  clearTimeout(toastTimer)
  toastTimer=setTimeout(()=>$('toast').hidden=true,3000)
}
function err(error){toast(error.message||'请重新启动 YADC')}
function sheet(html){
  $('sheet').innerHTML=html
  $('modal').showModal()
}
$('close').onclick=()=>$('modal').close()
const locations=[['home','个人目录','文稿、视频、项目与应用数据','~'],['disk','整个数据卷','包括用户目录、应用程序和隐藏目录',rootData],['apps','应用程序','比较逻辑大小与实际磁盘占用','/Applications'],['clock','系统临时文件','检查 /private/var 的占用和权限缺口','/private/var']]
function home(s){
  $('main').innerHTML='<div class="sub">Mac 可用空间</div><div class="big">'+bytes(s.free)+'<small>共 '+bytes(s.capacity)+'</small></div>'+bar(s.capacity-s.free,s.capacity,'capacity')+'<p>已用 '+bytes(s.capacity-s.free)+'</p><h2>选择扫描位置</h2>'+
    locations.map(([i,n,d],j)=>'<button class="location" data-loc="'+j+'">'+icon(i)+'<span><b>'+n+'</b><small>'+d+'</small></span>'+icon('right')+'</button>').join('')+
    '<form id="openPath"><input required placeholder="粘贴文件夹路径，如 ~/Downloads" aria-label="文件夹路径"><button class="solid">扫描</button></form><p>仅在本机读取文件元数据。不会修改文件，也不会上传目录。</p>'
  $('openPath').onsubmit=e=>{e.preventDefault();select(e.target.querySelector('input').value.trim()).catch(err)}
}
async function select(root){
  const s=await api(root?'select':'home',{path:root})
  gen=-1
  await sync(s)
}
$('brand').onclick=$('swap').onclick=()=>select(null).catch(err)
$('refresh').onclick=async()=>{try{await api('refresh');await poll()}catch(e){err(e)}}
function reset(){
  ticket++;scope='level';opened=[];query='';limit=100;data=null
}
async function sync(s){
  if(gen!==s.generation){
    reset();gen=s.generation;path=s.root
    $('swap').hidden=$('refresh').hidden=!path
    if(!path){home(s);$('activity').textContent='本机只读';return}
  }
  if(!s.root)return
  scanning=!!s.busy
  $('refresh').disabled=scanning
  $('activity').textContent=scanning?'更新中':data?.watching?'自动更新':'本机只读'
  if(!s.ready){
    $('main').innerHTML='<div class="empty"><h1>正在扫描</h1><p>'+esc(s.root)+'</p><h2>'+s.progress.toLocaleString()+' 个目录</h2><button class="textLink" data-home>停止扫描</button></div>'
    return
  }
  if(!data||data.version!==s.version)await load()
}
async function poll(){
  if(polling)return
  polling=true
  try{
    const s=await api('status')
    if(s.root||gen!==s.generation)await sync(s)
  }catch(e){$('activity').textContent='连接中断';err(e)}
  finally{polling=false}
}
async function load(){
  const id=++ticket
  let result
  try{result=await api('page',{path,scope,logical,query,limit,opened})}
  catch(e){
    if(id!==ticket)return
    if(data && path!==data.root){path=data.root;scope='level';return load()}
    throw e
  }
  if(id!==ticket)return
  data=result
  render()
  if(!scanning)$('activity').textContent=data.watching?'自动更新':'手动刷新'
}
function tabs(){
  const tab=['level','open','all'].includes(scope)?'list':scope
  const n=data.review
  return '<nav>'+[['list','排行'],['marked','标记 '+n.marked.length],['skipped','跳过 '+n.skipped.length],['history','巡检']].map(([id,str])=>'<button class="'+(tab===id?'active':'')+'" data-scope="'+(id==='list'?'level':id)+'">'+str+'</button>').join('')+'</nav>'
}
function render(){
  const focus=document.activeElement?.id, prev=$(focus), start=prev?.selectionStart, end=prev?.selectionEnd, old=prev?.value
  const {here:r,review:v,root}=data
  const t=path===root?(root===rootData?'整个数据卷':name(root)):title(path)
  const sub=path!==root
  const back=sub?'<button aria-label="上一级" data-up>'+icon('back')+'<span class="cut">'+esc(name(parent(path)))+'</span></button>':''
  let html='<div class="crumb flex">'+back+'<span class="cut grow" title="'+esc(path)+'" dir="rtl"><bdi>'+esc(path)+'</bdi></span><button data-detail>空间构成</button></div>'+
    '<div class="pair"><h1 class="cut">'+esc(t)+'</h1><div class="metric">'+bytes(metric(r.size))+'</div></div>'+
    '<div class="stats flex">'+(logical?'占用 '+bytes(r.size.disk):'逻辑 '+bytes(r.size.logical))+'<i>·</i>'+r.size.files.toLocaleString()+' 个文件'+(r.size.errors?'<button data-detail class="warn">'+r.size.errors+' 处未读</button>':'')+'</div>'+tabs()
  if(scope==='history')html+=historyPanel()
  else{
    if(scope==='marked'){
      const gain=data.free-(v.baseFree??data.free)
      html+='<section class="smallbox"><div class="pair">目标 GB <input id="goal" type="number" value="'+v.goalGB+'" min="1" max="100000"><button data-reset>重设起点</button></div>'+bar(gain,v.goalGB*1e9)+pair('标记占用 · 去重后',bytes(data.planBytes))+pair('可用空间净变化',bytes(gain))+'<p>标记只用于核对。以卷的实际空闲变化为准。</p></section>'
    }else if(scope==='skipped'){
      html+='<p>跳过项不参与排名，恢复后会重新计入。</p>'
    }else{
      html+='<div class="seg">'+[['level','当前层'],['open','逐层展开'],['all','全部文件夹']].map(([k,n])=>'<button data-scope="'+k+'" class="'+(scope===k?'active':'')+'">'+n+'</button>').join('')+'</div>'
      if(scope==='open')html+='<div class="pair"><small>展开后，子项直接加入本榜。</small>'+(opened.length?'<button data-collapse>全部收起</button>':'')+'</div>'
      if(metric(r.ranked)!==metric(r.size))html+='<p style="margin-top:10px">扣除跳过项后，参与排名 '+bytes(metric(r.ranked))+'</p>'
    }
    html+='<div class="toolbar flex"><input id="search" type="search" placeholder="筛选路径" aria-label="筛选路径" value="'+esc(query)+'"><span class="grow"></span><select id="metric" aria-label="排序依据"><option value="disk">磁盘占用 ↓</option><option value="logical" '+(logical?'selected':'')+'>逻辑大小 ↓</option></select></div>'
    html+=data.rows.map(rowHTML).join('')||'<div class="empty">'+(scope==='marked'?'点书签标记需要核对的项目':scope==='skipped'?'还没有跳过的项目':'没有可显示的项目')+'</div>'
    if(data.count>data.rows.length && limit<5000)html+='<button class="full" data-more>继续显示 · 共 '+data.count.toLocaleString()+' 项</button>'
    else if(data.count>5000)html+='<p>显示前 5,000 项，请用筛选路径缩小范围。</p>'
    html+='<p class="pair"><span>'+data.count.toLocaleString()+' 项</span><span>可用 '+bytes(data.free)+'</span></p>'
  }
  $('main').innerHTML=html
  if(focus&&$(focus)&&['search','threshold','goal'].includes(focus)){
    $(focus).value=old;$(focus).focus({preventScroll:true})
    if(start!=null)$(focus).setSelectionRange(start,end)
  }
}
function rowHTML(r,i){
  const marked=data.review.marked.includes(r.path), skip=scope==='skipped'
  const amount=metric(r.ranked)
  const extra=parent(r.path)!==path?parent(r.path).replace(data.root+'/',''):''
  const msg=(skip?'恢复 ':'跳过 ')+name(r.path)
  return '<div class="item" data-id="'+i+'"><button class="entry" data-enter title="'+esc(r.path)+'">'+icon(r.folder?'folder':'file')+
    '<div class="grow"><div class="pair"><strong class="cut">'+esc(title(r.path))+(r.size.errors?' <span class="warn">!</span>':'')+'</strong><b>'+bytes(amount)+'</b></div>'+
    (extra?'<small class="cut" dir="rtl"><bdi>'+esc(extra)+'</bdi></small>':'')+
    (amount!==metric(r.size)?'<small>总计 '+bytes(metric(r.size))+'</small>':'')+
    bar(amount,metric(data.rows[0].ranked))+'</div></button>'+
    (skip?'':'<button class="icon '+(marked?'marked':'')+'" data-mark title="'+(marked?'取消标记':'标记')+'" aria-label="标记 '+esc(name(r.path))+'" '+(r.ranked.files!==r.size.files?'disabled':'')+'>'+icon('mark')+'</button>')+
    '<button class="icon" data-skip title="'+esc(msg)+'" aria-label="'+esc(msg)+'">'+icon(skip?'undo':'skip')+'</button></div>'
}
function historyPanel(){
  const hist=data.history, [a,b]=hist
  let h='<h2>巡检范围</h2><p>'+esc(data.root)+'</p><div class="smallbox"><div class="pair">可用空间警戒线 GB<input id="threshold" type="number" min="1" value="'+(a?.threshold||100)+'"></div><button class="textLink" data-record>记录当前用量</button></div>'
  if(a&&b){
    h+=pair('与上次相比 · 可用空间',bytes(a.free-b.free))
    const growth=Object.keys(a.largest).filter(k=>a.largest[k]>b.largest[k]).sort((x,y)=>a.largest[y]-b.largest[y]-a.largest[x]+b.largest[x])
    h+=growth.slice(0,5).map(k=>pair(k,'+'+bytes(a.largest[k]-b.largest[k]))).join('')
  }
  return h+'<p>只记录用量和前 20 项。</p>'+hist.map(x=>'<div class="smallbox">'+new Date((x.date+978307200)*1000).toLocaleString()+(x.free<x.threshold*1e9?' · 低于警戒线':'')+pair('可用',bytes(x.free))+pair('已扫描',bytes(x.size.disk))+'<small>'+x.size.errors+' 处未读</small></div>').join('')
}
function detail(){
  const d=data
  const diff=d.capacity-d.free-Object.values(d.volumes).reduce((a,b)=>a+b,0)-d.rootSize.disk
  sheet('<h1>磁盘空间构成</h1>'+bar(d.capacity-d.free,d.capacity,'capacity')+pair('容量',bytes(d.capacity))+pair('可用',bytes(d.free))+Object.entries(d.volumes).map(([k,n])=>pair(k,bytes(n))).join('')+pair('扫描范围',bytes(d.rootSize.disk))+pair('其他数据与差额',bytes(diff))+
    '<p>包含扫描范围以外的数据、快照、权限缺口和文件系统开销。APFS 共享块可能重复估算，差额不能当作可释放量。</p><h2>本层</h2>'+pair('逻辑大小',bytes(d.here.size.logical))+pair('磁盘占用',bytes(d.here.size.disk))+pair('压缩标记',d.here.size.compressed+' 个文件')+
    (d.root===rootData?'<h2>数据卷主要目录</h2>'+d.primary.map(r=>pair(r.path,bytes(r.size.disk))).join(''):'')+
    '<h2>未完整读取 · '+d.rootSize.errors+' 处</h2>'+d.examples.map(p=>'<p>'+esc(p)+'</p>').join('')+
    ((d.root===rootData||d.root==='/private/var')?'<p>历史临时文件可检查 /private/var/dirs_cleaner。没有权限时不估算其大小。</p>':''))
}
async function copy(text){
  try{await navigator.clipboard.writeText(text);toast('已复制路径')}
  catch{sheet('<h2>复制路径</h2><textarea rows="9" style="width:100%">'+esc(text)+'</textarea>');$('sheet').querySelector('textarea').select()}
}
function openDir(p){path=p;scope='level';opened=[];query='';limit=100;window.scrollTo(0,0);return load()}
async function click(b){
  const a=b.dataset
  if('loc'in a)return select(locations[a.loc][3])
  if('home'in a)return select(null)
  if('detail'in a)return detail()
  if('up'in a)return openDir(parent(path))
  if('scope'in a){scope=a.scope;limit=100;query='';return load()}
  if('more'in a){limit+=100;return load()}
  if('collapse'in a){opened=[];return load()}
  if('reset'in a){await api('reset');return load()}
  if('record'in a){await api('record',{threshold:Number($('threshold').value)});await load();return toast('已记录')}
  const r=data.rows[b.closest('.item')?.dataset.id]
  if(!r)return
  if('enter'in a){
    if(!r.folder||scope==='skipped')return sheet('<h2>'+esc(r.path)+'</h2>'+pair('磁盘占用',bytes(r.size.disk))+pair('逻辑大小',bytes(r.size.logical))+'<button data-copy-path>复制路径</button>')
    if(scope==='open'&&r.size.files){opened.push(r.path);return load()}
    return openDir(r.path)
  }
  if('mark'in a||'skip'in a){
    await api('mark'in a?'mark':'skip',{path:r.path})
    await load()
  }
}
$('main').onclick=e=>{const b=e.target.closest('button');if(b)click(b).catch(err)}
$('main').oninput=e=>{if(e.target.id==='search'){query=e.target.value;limit=100;clearTimeout(timer);timer=setTimeout(()=>load().catch(err),180)}}
$('main').onchange=async e=>{
  try{
    if(e.target.id==='metric'){logical=e.target.value==='logical';await load()}
    if(e.target.id==='goal'){await api('goal',{goal:Number(e.target.value)});await load()}
  }catch(error){err(error)}
}
$('sheet').onclick=e=>{if(e.target.hasAttribute('data-copy-path'))copy($('sheet').querySelector('h2').textContent)}
poll()
setInterval(()=>{if(!document.hidden)poll()},2300)
document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll()})
