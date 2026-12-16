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
  more:'M5 12h.01M12 12h.01M19 12h.01',copy:'M9 9h12v12H9zM5 15H3V3h12v2',check:'M4 4h16v16H4zM8 12l3 3 5-6',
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
let globalMode=false, localView=null, branches=[], activeRoot=null, switching=false
let loading=0, progress=0, cold=true, selected=new Set(), menuRow=null, previewID=0
const flat=()=>globalMode&&scope==='global'
const below=(p,base)=>p===base||p.startsWith(base+'/')
function setGlobal(enabled){
  globalMode=enabled
  $('global').setAttribute('aria-checked',String(enabled))
  $('global').title=enabled?'切换回路径导航':'从个人目录开始，跨层排列文件夹'
}
async function toggleGlobal(enabled){
  if(switching||enabled===globalMode)return
  switching=true
  const previous=localView
  if(enabled)localView={root:activeRoot,path,scope,query,opened,limit}
  setGlobal(enabled)
  ticket++
  let s
  try{
    const target=enabled?'~':previous?.root||activeRoot
    s=target?await api('select',{path:target}):await api('status')
  }catch(error){setGlobal(!enabled);throw error}
  finally{switching=false}
  history.replaceState(null,'',location.pathname+location.search+(enabled?'#global':''))
  gen=-1
  await sync(s,enabled?null:previous)
  window.scrollTo(0,0)
}
$('global').onclick=()=>toggleGlobal(!globalMode).catch(err)
async function api(action,args={}){
  const res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-YADC':'1'},body:JSON.stringify({action,generation:gen,...args})})
  const result=await res.json()
  if(!res.ok)throw new Error(result.error||'无法读取，请刷新页面')
  return result
}
function toast(message){
  const host=$('modal').open?$('modal'):document.body
  if($('toast').parentElement!==host)host.append($('toast'))
  $('toast').textContent=message
  $('toast').hidden=false
  clearTimeout(toastTimer)
  toastTimer=setTimeout(()=>$('toast').hidden=true,3000)
}
function err(error){toast(error.message||'请重新启动 YADC')}
function sheet(html){
  $('sheet').innerHTML=html
  if(!$('modal').open)$('modal').showModal()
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
  if(switching)return
  switching=true
  ticket++
  let s
  try{s=await api(root?'select':'home',{path:root})}finally{switching=false}
  setGlobal(false)
  history.replaceState(null,'',location.pathname+location.search)
  localView=null
  branches=[]
  gen=-1
  await sync(s)
}
$('brand').onclick=$('swap').onclick=()=>select(null).catch(err)
$('refresh').onclick=async()=>{
  try{
    $('activity').textContent='更新中'
    await api('refresh')
    await poll()
  }catch(e){err(e)}
}
function reset(){
  clearTimeout(timer)
  selected.clear()
  $('menu').close()
  $('modal').close()
  ticket++;scope=globalMode?'global':'level';opened=[];query='';limit=100;data=null
}
function showProgress(){
  const label=$('progress')
  if(label)label.textContent=progress?'已扫描 '+progress.toLocaleString()+' 个目录':'正在统计文件夹'
}
async function sync(s,restore=null){
  if(gen!==s.generation){
    if(gen>=0&&activeRoot!==s.root){setGlobal(false);branches=[]}
    reset();gen=s.generation;path=activeRoot=s.root
    if(restore?.root===activeRoot&&activeRoot)({path,scope,query,opened,limit}=restore)
    $('swap').hidden=$('refresh').hidden=!path
    if(!path){cold=false;home(s);$('activity').textContent='本机只读';return}
  }
  if(!s.root)return
  cold=!s.ready
  progress=s.progress||0
  scanning=!!s.busy
  $('refresh').disabled=scanning
  $('activity').textContent=cold?'统计中':scanning?'更新中':data?.watching?'自动更新':'本机只读'
  if(!s.ready&&!s.partial){
    if(!$('progress'))$('main').innerHTML='<div class="initial"><h1>'+esc(globalMode?'全局排行':name(s.root))+'</h1><p id="progress"></p></div>'
    showProgress()
    return
  }
  showProgress()
  if(!data||data.version!==s.version)await load(!!data)
}
async function poll(){
  if(polling||switching||loading)return
  polling=true
  try{
    const old=ticket
    const s=await api('status')
    if(!switching&&ticket===old&&(s.root||gen!==s.generation))await sync(s)
  }catch(e){$('activity').textContent='连接中断';err(e)}
  finally{polling=false}
}
async function load(background=false){
  const id=background?ticket:++ticket
  if(!background)loading=id
  try{
    const params=flat()?{path:activeRoot,scope:'open',foldersOnly:true,logical,query,limit,opened:branches}:
      {path,scope,logical,query,limit,opened}
    const result=await api('page',params)
    if(id!==ticket)return
    data=result
    render()
    if(!scanning)$('activity').textContent=data.watching?'自动更新':'手动刷新'
  }catch(e){
    if(id!==ticket)return
    if(path!==activeRoot){path=activeRoot;scope='level';return load()}
    throw e
  }finally{if(loading===id)loading=0}
}
function tabs(){
  const tab=['level','open','all','global'].includes(scope)?'list':scope
  const n=data.review
  return '<nav>'+[['list','排行'],['marked','标记 '+n.marked.length],['skipped','跳过 '+n.skipped.length],['history','巡检']].map(([id,str])=>'<button class="'+(tab===id?'active':'')+'" data-scope="'+(id==='list'?(globalMode?'global':'level'):id)+'">'+str+'</button>').join('')+'</nav>'
}
function globalTools(){
  const hint='<small>点击展开，点「…」预览或多选</small>'
  if(!branches.length)return '<div class="branchbar">'+hint+'</div>'
  const chips=branches.map((p,i)=>'<button data-fold="'+i+'" title="收起 '+esc(p)+'">'+icon('undo')+'<span class="cut">'+esc(p.slice(activeRoot.length+1))+'</span></button>')
  const open=$('branches')?.open?' open':''
  return '<div class="branchbar"><details id="branches"'+open+'><summary>已展开 '+branches.length+' 个文件夹</summary><div class="chips">'+chips.join('')+'</div></details><button data-collapse>全部收起</button></div>'
}
function region(id,html){
  const node=$(id)
  if(node.sourceHTML!==html){node.innerHTML=html;node.sourceHTML=html}
}
function updateRows(){
  const list=$('items')
  const old=new Map([...list.children].map(el=>[el.rowPath,el]))
  let cursor=list.firstElementChild
  const template=document.createElement('template')
  data.rows.forEach((r,i)=>{
    const source=rowHTML(r)
    let el=old.get(r.path)
    if(el&&el.sourceHTML!==source){
      if(cursor===el)cursor=el.nextElementSibling
      el.remove()
      el=null
    }
    if(!el){
      template.innerHTML=source
      el=template.content.firstElementChild
      el.rowPath=r.path
      el.sourceHTML=source
    }
    old.delete(r.path)
    if(el.dataset.id!==String(i)){
      el.dataset.id=i
      const rank=el.querySelector('.rank')
      if(rank)rank.textContent=i+1
    }
    if(el!==cursor)list.insertBefore(el,cursor)
    cursor=el.nextElementSibling
  })
  old.forEach(el=>el.remove())
}
function render(){
  const focus=document.activeElement?.id, prev=$(focus), start=prev?.selectionStart, end=prev?.selectionEnd, old=prev?.value
  const {here:r,review:v,root}=data
  const t=globalMode?'全局排行':path===root?(root===rootData?'整个数据卷':name(root)):title(path)
  const sub=path!==root
  const back=sub?'<button aria-label="上一级" data-up>'+icon('back')+'<span class="cut">'+esc(name(parent(path)))+'</span></button>':''
  const location=globalMode?'<span class="flex grow" title="'+esc(root)+'">'+icon('home')+'个人目录</span>':back+'<span class="cut grow" title="'+esc(path)+'" dir="rtl"><bdi>'+esc(path)+'</bdi></span>'
  let html='<div class="crumb flex">'+location+'<button data-detail>空间构成</button></div>'+
    '<div class="pair"><h1 class="cut">'+esc(t)+'</h1><div class="metric">'+(data.partial&&path===root?'<small>已统计 </small>':'')+bytes(metric(r.size))+'</div></div>'+
    (data.partial?'<div class="stats flex"><span id="progress"></span><i>·</i>排行实时更新</div>':'<div class="stats flex">'+(logical?'占用 '+bytes(r.size.disk):'逻辑 '+bytes(r.size.logical))+'<i>·</i>'+r.size.files.toLocaleString()+' 个文件'+(r.size.errors?'<button data-detail class="warn">'+r.size.errors+' 处未读</button>':'')+'</div>')+tabs()
  if(!$('items'))$('main').innerHTML='<div id="summary"></div><div id="tools"></div><div id="filter"></div><div id="batch"></div><div id="items"></div><div id="tail"></div>'
  region('summary',html)
  showProgress()
  html=''
  if(scope==='history'){
    html=historyPanel()
    region('tools',html)
    for(const id of ['filter','batch','tail'])region(id,'')
    $('items').replaceChildren()
  }
  else{
    if(scope==='marked'){
      const gain=data.free-(v.baseFree??data.free)
      html+='<section class="smallbox"><div class="pair">目标 GB <input id="goal" type="number" value="'+v.goalGB+'" min="1" max="100000"><button data-reset>重设起点</button></div>'+bar(gain,v.goalGB*1e9)+pair('标记占用 · 去重后',bytes(data.planBytes))+pair('可用空间净变化',bytes(gain))+'<p>标记只用于核对。以卷的实际空闲变化为准。</p></section>'
    }else if(scope==='skipped'){
      html+='<p>跳过项不参与排名，恢复后会重新计入。</p>'
    }else{
      html+=flat()?globalTools():'<div class="seg">'+[['level','当前层'],['open','逐层展开'],['all','全部文件夹']].map(([k,n])=>'<button data-scope="'+k+'" class="'+(scope===k?'active':'')+'">'+n+'</button>').join('')+'</div>'
      if(scope==='open')html+='<div class="pair"><small>展开后，子项直接加入本榜。</small>'+(opened.length?'<button data-collapse>全部收起</button>':'')+'</div>'
      if(metric(r.ranked)!==metric(r.size))html+='<p style="margin-top:10px">扣除跳过项后，参与排名 '+bytes(metric(r.ranked))+'</p>'
    }
    region('tools',html)
    html='<div class="toolbar flex"><input id="search" type="search" placeholder="筛选路径" aria-label="筛选路径"><span class="grow"></span><select id="metric" aria-label="排序依据"><option value="disk">磁盘占用 ↓</option><option value="logical" '+(logical?'selected':'')+'>逻辑大小 ↓</option></select></div>'
    region('filter',html)
    if($('search').value!==query)$('search').value=query
    region('batch',batchHTML())
    updateRows()
    html=data.rows.length?'':'<div class="empty">'+(scope==='marked'?'点书签标记需要核对的项目':scope==='skipped'?'还没有跳过的项目':'没有可显示的项目')+'</div>'
    if(data.count>data.rows.length && (flat()||limit<5000))html+='<button class="full" data-more>继续显示 · 共 '+data.count.toLocaleString()+' 项</button>'
    else if(data.count>5000)html+='<p>显示前 5,000 项，请用筛选路径缩小范围。</p>'
    html+='<p class="pair"><span>'+data.count.toLocaleString()+(flat()?' 个文件夹':' 项')+'</span><span>可用 '+bytes(data.free)+'</span></p>'
    region('tail',html)
  }
  if(focus&&$(focus)&&prev!==$(focus)&&['threshold','goal'].includes(focus)){
    $(focus).value=old;$(focus).focus({preventScroll:true})
    if(start!=null)$(focus).setSelectionRange(start,end)
  }
}
function batchHTML(){
  if(!selected.size)return ''
  return '<strong>已选 '+selected.size+'</strong><button data-bulk="copy">复制路径</button>'+
    (scope==='skipped'?'':'<button data-bulk="mark">标记</button>')+
    '<button data-bulk="skip">'+(scope==='skipped'?'恢复':'跳过')+'</button><button data-bulk="cancel">取消</button>'
}
function rowHTML(r){
  const marked=data.review.marked.includes(r.path), skip=scope==='skipped'
  const amount=metric(r.ranked)
  const extra=parent(r.path)!==path?parent(r.path).replace(data.root+'/',''):''
  const fold=flat()&&extra?'返回上一级，收起 '+parent(r.path).slice(data.root.length+1):''
  const action=flat()?(r.pending||!r.hasChildren?'查看内容':'展开')+' · ':''
  const checked=selected.has(r.path)
  const head=selected.size?'<input data-check type="checkbox" aria-label="选择 '+esc(name(r.path))+'" '+(checked?'checked':'')+'>':flat()?'<span class="rank"></span>':''
  return '<div class="item'+(checked?' chosen':'')+'">'+head+'<button class="entry" data-enter title="'+esc(action+r.path)+'">'+icon(r.folder?'folder':'file')+
    '<div class="grow"><div class="pair"><strong class="cut">'+esc(title(r.path))+(r.size.errors?' <span class="warn">!</span>':'')+'</strong>'+(r.pending?'<small>统计中</small>':'<b>'+bytes(amount)+'</b>')+'</div>'+
    (extra?'<small class="cut" dir="rtl"><bdi>'+esc(extra)+'</bdi></small>':'')+
    (amount!==metric(r.size)?'<small>总计 '+bytes(metric(r.size))+'</small>':'')+
    (r.pending?'<div class="bar"></div>':bar(amount,metric(data.rows[0].ranked)))+'</div></button>'+
    (selected.size?'':(fold?'<button class="icon fold" data-parent aria-label="'+esc(fold)+'" title="'+esc(fold)+'">'+icon('undo')+'</button>':flat()&&branches.length?'<span class="icon fold-space" aria-hidden="true">'+icon('undo')+'</span>':'')+
    (skip?'':'<button class="icon '+(marked?'marked':'')+'" data-mark title="'+(marked?'取消标记':'标记')+'" aria-label="标记 '+esc(name(r.path))+'" '+(r.ranked.files!==r.size.files?'disabled':'')+'>'+icon('mark')+'</button>'))+
    '<button class="icon more" data-menu aria-haspopup="dialog" aria-label="更多操作 '+esc(name(r.path))+'" title="更多操作">'+icon('more')+'</button></div>'
}
function historyPanel(){
  const hist=data.history, [a,b]=hist
  let h='<h2>巡检范围</h2><p>'+esc(data.root)+'</p><div class="smallbox"><div class="pair">可用空间警戒线 GB<input id="threshold" type="number" min="1" value="'+(a?.threshold||100)+'"></div><button class="textLink" data-record '+(data.partial?'disabled':'')+'>'+(data.partial?'扫描完成后可记录':'记录当前用量')+'</button></div>'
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
  catch{sheet('<h2>复制路径</h2><p>浏览器未允许写入剪贴板，请按 ⌘C 复制。</p><textarea readonly rows="7" style="width:100%">'+esc(text)+'</textarea>');$('sheet').querySelector('textarea').select()}
}
const menu=$('menu')
function rowMenu(r,anchor,point){
  const skipped=scope==='skipped', marked=data.review.marked.includes(r.path)
  const option=(id,symbol,label,disabled=false)=>'<button data-do="'+id+'" '+(disabled?'disabled':'')+'>'+icon(symbol)+label+'</button>'
  menuRow=r
  menu.innerHTML='<strong class="cut">'+esc(name(r.path))+'</strong>'+
    option('preview',r.folder?'folder':'file',r.folder?'查看内容':'查看信息')+
    option('copy','copy','复制路径')+
    option('multi','check',selected.has(r.path)?'取消选中':selected.size?'加入多选':'多选')+
    '<hr>'+(skipped?'':option('mark','mark',marked?'取消标记':'标记',r.ranked.files!==r.size.files))+
    option('skip',skipped?'undo':'skip',skipped?'恢复到排行':'跳过')
  const rect=anchor.getBoundingClientRect()
  menu.showModal()
  const x=point?point.clientX:rect.right-menu.offsetWidth
  const y=point?point.clientY:rect.bottom+4
  menu.style.left=Math.max(6,Math.min(innerWidth-menu.offsetWidth-6,x))+'px'
  menu.style.top=Math.max(6,Math.min(innerHeight-menu.offsetHeight-6,y+menu.offsetHeight>innerHeight-6?(point?y:rect.top)-menu.offsetHeight-4:y))+'px'
}
function toggleSelection(p){
  if(selected.has(p))selected.delete(p)
  else selected.add(p)
  render()
}
async function bulk(op){
  const paths=Array.from(selected)
  if(op==='copy')return copy(paths.join('\n'))
  if(op!=='cancel')await api(op,{paths,enabled:scope!=='skipped'})
  selected.clear()
  if(op==='cancel')return render()
  await load()
}
let stack=[], previewPage=null
async function preview(r,limit=40){
  const id=++previewID
  const heading='<div class="flex peekHead">'+(stack.length>1?'<button data-prev aria-label="返回预览上一级">'+icon('back')+'</button>':'')+
    '<h1 class="cut grow">'+esc(name(r.path))+'</h1><button data-copy-folder aria-label="复制路径" title="复制路径">'+icon('copy')+'</button></div>'+
    '<p class="peekPath">'+esc(r.path)+'</p>'
  if(!r.folder){
    sheet(heading+pair('磁盘占用',bytes(r.size.disk))+pair('逻辑大小',bytes(r.size.logical)))
    return
  }
  if(!$('modal').open)sheet('<p>正在读取 '+esc(name(r.path))+'…</p>')
  let p
  try{p=await api('page',{path:r.path,scope:'level',preview:true,logical,limit})}
  catch(e){if(id===previewID)sheet(heading+'<p>'+esc(e.message)+'</p>');return}
  if(id!==previewID||!$('modal').open)return
  previewPage=p
  const size=p.here.size
  const sub=p.here.pending?'统计中':bytes(size.disk)+' 磁盘占用 · '+bytes(size.logical)+' 逻辑大小'
  const top=limit>40?$('sheet').querySelector('.contents')?.scrollTop:0
  $('sheet').innerHTML=heading+'<div class="peekSize">'+esc(sub)+'</div>'+
    '<p>直接子项 '+p.count.toLocaleString()+' 个'+(size.errors?' · '+size.errors+' 处未读':'')+'</p>'+
    '<div class="contents">'+p.rows.map((child,i)=>{
      const canEnter=child.folder&&!p.here.pending
      return '<button class="peek" data-peek="'+i+'" title="'+esc(child.path)+'" '+(p.here.pending&&child.folder?'disabled':'')+'>'+icon(child.folder?'folder':'file')+
        '<span class="grow"><span class="pair"><span class="cut">'+esc(name(child.path))+'</span><b>'+(child.pending?'统计中':bytes(metric(child.size)))+'</b></span>'+
        (child.pending?'':bar(metric(child.size),Math.max(metric(size),metric(p.rows[0].size))))+'</span>'+(canEnter?icon('right'):'')+'</button>'
    }).join('')+(!p.rows.length?'<p>'+(size.errors?'无法读取此文件夹':'此文件夹为空')+'</p>':'')+
    (p.count>p.rows.length?(p.rows.length<5000?'<button class="textLink" data-preview-more>继续显示</button>':'<p>预览显示前 5,000 项。</p>'):'')+'</div>'
  $('sheet').querySelector('.contents').scrollTop=top||0
}
function inspect(r){
  stack=[r]
  return preview(r)
}
$('modal').onclose=()=>{previewID++;previewPage=null}
$('sheet').onclick=async e=>{
  const button=e.target.closest('button')
  if(!button)return
  const a=button.dataset
  try{
    if('copyFolder'in a)return copy(stack.at(-1).path)
    if('prev'in a){stack.pop();await preview(stack.at(-1))}
    if('previewMore'in a)await preview(stack.at(-1),previewPage.rows.length+100)
    if('peek'in a){
      const row=previewPage.rows[Number(a.peek)]
      stack.push(row)
      await preview(row)
    }
  }catch(e){err(e)}
}
menu.onclick=async e=>{
  const button=e.target.closest('[data-do]')
  if(!button){if(e.target===menu)menu.close();return}
  const op=button.dataset.do,r=menuRow
  menu.close()
  try{
    if(op==='preview')await inspect(r)
    if(op==='copy')await copy(r.path)
    if(op==='multi')toggleSelection(r.path)
    if(op==='mark'||op==='skip'){
      await api(op,{path:r.path})
      selected.delete(r.path)
      await load()
    }
  }catch(e){err(e)}
}
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&selected.size&&!menu.open&&!$('modal').open)bulk('cancel')
})
function openDir(p){path=p;scope='level';opened=[];query='';limit=100;window.scrollTo(0,0);return load()}
function foldBranch(base){
  if(!flat()||base===activeRoot||!branches.includes(base))return
  branches=branches.filter(p=>!below(p,base))
  query=''
  return load()
}
function expandBranch(r){
  if(r.pending||r.hasChildren===false)return inspect(r)
  if(!branches.includes(r.path))branches.push(r.path)
  query=''
  return load()
}
async function click(b){
  const a=b.dataset
  if('loc'in a)return select(locations[a.loc][3])
  if('home'in a)return select(null)
  if('detail'in a)return detail()
  if('up'in a)return openDir(parent(path))
  if('bulk'in a)return bulk(a.bulk)
  if('scope'in a){selected.clear();scope=a.scope;limit=100;query='';return load()}
  if('more'in a){limit+=100;return load()}
  if('fold'in a)return foldBranch(branches[Number(a.fold)])
  if('collapse'in a){if(flat())branches=[];else opened=[];query='';return load()}
  if('reset'in a){await api('reset');return load()}
  if('record'in a){await api('record',{threshold:Number($('threshold').value)});await load();return toast('已记录')}
  const r=data?.rows[b.closest('.item')?.dataset.id]
  if(!r)return
  if('parent'in a)return foldBranch(parent(r.path))
  if('menu'in a)return rowMenu(r,b)
  if('check'in a||('enter'in a&&selected.size))return toggleSelection(r.path)
  if('enter'in a){
    if(!r.folder||r.pending||scope==='skipped')return inspect(r)
    if(flat())return expandBranch(r)
    if(globalMode){
      let ancestor=parent(r.path)
      while(ancestor!==activeRoot&&ancestor!=='/'){
        if(!branches.includes(ancestor))branches.push(ancestor)
        ancestor=parent(ancestor)
      }
      scope='global';query='';return load()
    }
    if(scope==='open'&&r.size.files){opened.push(r.path);return load()}
    return openDir(r.path)
  }
  if('mark'in a||'skip'in a){
    await api('mark'in a?'mark':'skip',{path:r.path})
    await load()
  }
}
$('main').onclick=e=>{const b=e.target.closest('button,[data-check]');if(b)click(b).catch(err)}
$('main').oncontextmenu=e=>{
  const item=e.target.closest('.item')
  if(!item||!data)return
  const row=data.rows[item.dataset.id]
  if(!row)return
  e.preventDefault()
  rowMenu(row,item,e)
}
$('main').oninput=e=>{if(e.target.id==='search'){query=e.target.value;limit=100;clearTimeout(timer);timer=setTimeout(()=>load().catch(err),180)}}
$('main').onchange=async e=>{
  try{
    if(e.target.id==='metric'){logical=e.target.value==='logical';await load()}
    if(e.target.id==='goal'){await api('goal',{goal:Number(e.target.value)});await load()}
  }catch(error){err(error)}
}
if(location.hash==='#global')toggleGlobal(true).catch(err)
else poll()
async function tick(){
  if(!document.hidden)await poll()
  setTimeout(tick,cold?550:scanning?1000:2300)
}
setTimeout(tick,180)
document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll()})
