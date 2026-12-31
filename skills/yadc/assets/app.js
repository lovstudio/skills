'use strict'
const $ = id => document.getElementById(id)
const esc = text => String(text).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const icons = {
  left:'m15 6-6 6 6 6',up:'M12 20V4m-7 7 7-7 7 7',down:'m6 9 6 6 6-6',
  finder:'M14 4h6v6M20 4 10 14M10 5H5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-5',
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
$('back').innerHTML=icon('left')
$('forward').innerHTML=icon('right')
const bytes = n => {
  let i=0
  while(Math.abs(n)>=1000 && i<5){n/=1000;i++}
  return n.toFixed(i?2:0)+' '+['B','KB','MB','GB','TB','PB'][i]
}
const name = p => p.split('/').pop() || '/'
const aliases = new Map([['com.tencent.xinwechat','微信 · WeChat'],['com.docker.docker','Docker'],['dirs_cleaner','历史临时目录 · dirs_cleaner']])
const title = p => aliases.get(name(p).toLowerCase()) || name(p)
const parent = p => p.slice(0,p.lastIndexOf('/')) || '/'
const metric = size => mainList.amount(size)
const opensFolder=r=>r.folder&&!r.cloudOnly&&!/\.(app|bundle|pkg|plugin|framework|kext|appex)$/i.test(r.path)
function pathLabel(p,folder=true,home=false){
  const label=folder?'在 Finder 中打开':'在 Finder 中显示'
  return '<button class="finderPath" data-finder="'+esc(encodeURIComponent(p))+'" title="'+label+' · '+esc(p)+'" aria-label="'+label+' '+esc(p)+'">'+
    (home?icon('home')+'个人目录':'<span class="cut" dir="rtl"><bdi>'+esc(p)+'</bdi></span>')+icon('finder')+'</button>'
}
document.addEventListener('click',e=>{
  const button=e.target.closest('[data-finder]')
  if(button)api('finder',{path:decodeURIComponent(button.dataset.finder)}).catch(err)
})
const pair=(key,value)=>'<div class="pair"><span>'+esc(key)+'</span><b>'+esc(value)+'</b></div>'
const bar = (value,total,cls='bar')=>'<div class="'+cls+'"><span style="width:'+Math.max(0,Math.min(100,100*value/Math.max(1,total)))+'%"></span></div>'
let gen=-1, data=null, path='', scope='level', opened=[], ticket=0, toastTimer, polling=false, scanning=false
const rootData='/System/Volumes/Data'
let globalMode=false, localView=null, branches=[], activeRoot=null, switching=false
let showParents=true
try{showParents=localStorage.getItem('yadc.showParents')!=='0'}catch{}
const branchPaths=()=>branches.map(b=>b.path)
let loading=0, cold=true, previewID=0
let cache=null
const reasons={first:'未找到已存索引',manual:'手动重扫',events:'文件变更记录不完整',timeout:'读取变更超时',
  changed:'目录或卷已变更',invalid:'索引校验失败',unavailable:'本机索引不可用',tooLarge:'超过缓存上限',lowSpace:'可用空间不足'}
const replaying=()=>cache?.state==='replaying'
const savedTime=()=>new Date(cache.savedAt*1000).toLocaleString()
const flat=()=>globalMode&&scope==='global'
const below=(p,base)=>p===base||p.startsWith(base+'/')

// Keep private paths in this tab. Only opaque IDs enter browser history.
const trail=[],session=crypto.randomUUID(),historyLimit=50
let position=-1,serial=0,restorePosition=null
history.scrollRestoration='manual'
function snapshot(){
  const first=window.scrollY>0&&mainList.mounted&&scope!=='history'
    ?[...mainList.items.children].find(el=>el.getBoundingClientRect().bottom>64):null
  return {root:activeRoot,path,scope,globalMode,localView:globalMode?localView:null,
    opened:[...opened],branches:[...branches],expanded:!!$('branches')?.open,
    ...mainList.params(),multi:mainList.multi,selected:[...mainList.selected],
    y:window.scrollY,anchor:first?.row.path,offset:first?.getBoundingClientRect().top}
}
function remember(){
  if(position>=0)trail[position].view=restorePosition||snapshot()
}
function travelButtons(){
  $('back').disabled=switching||position<=0
  $('forward').disabled=switching||position<0||position>=trail.length-1
}
function addVisit(replace=false){
  if(replace)trail.length=0
  else trail.splice(position+1)
  const id=session+'-'+(++serial)
  trail.push({id})
  if(trail.length>historyLimit)trail.shift()
  position=trail.length-1
  const url=location.pathname+location.search+(globalMode?'#global':'')
  if(replace||position===0)history.replaceState({yadc:id},'',url)
  else history.pushState({yadc:id},'',url)
  travelButtons()
}
function applyView(v){
  path=v.path;scope=v.scope;opened=[...v.opened];branches=[...v.branches]
  localView=v.localView
  mainList.reset()
  mainList.logical=v.logical;mainList.query=v.query;mainList.limit=v.limit
  mainList.multi=v.multi;mainList.selected=new Set(v.selected)
  restorePosition=v
}
function restoreScroll(){
  const v=restorePosition
  if(!v)return
  if($('branches'))$('branches').open=v.expanded
  const row=v.anchor&&[...mainList.items.children].find(el=>el.row.path===v.anchor)
  window.scrollTo(0,row?window.scrollY+row.getBoundingClientRect().top-v.offset:v.y)
  restorePosition=null
}
function navigate(change){
  if(switching)return
  remember()
  restorePosition=null
  clearTimeout(mainList.timer)
  change()
  addVisit()
  return load()
}
function travel(step){
  if(!switching&&trail[position+step])history.go(step)
}
$('back').onclick=()=>travel(-1)
$('forward').onclick=()=>travel(1)
async function followHistory(){
  // Browser gestures can arrive while a different scan root is still loading.
  // Finish its transition before saving the next view, then catch up to the cursor.
  if(switching)return
  const index=trail.findIndex(item=>item.id===history.state?.yadc)
  if(index<0||index===position)return
  const v=trail[index].view
  remember()
  position=index
  switching=true
  travelButtons()
  const id=++ticket
  clearTimeout(mainList.timer)
  for(const d of document.querySelectorAll('dialog[open]'))d.close()
  try{
    // Reuse the current scan even if the visible folder has changed.
    const s=v.root===activeRoot?null:await api(v.root?'select':'home',{path:v.root})
    if(id!==ticket)return
    setGlobal(v.globalMode)
    if(s){
      gen=-1
      await sync(s,v)
    }else if(v.root){
      applyView(v)
      await load()
    }
  }catch(e){
    err(e)
  }finally{
    switching=false
    travelButtons()
  }
  return followHistory()
}
window.addEventListener('popstate',followHistory)
function setGlobal(enabled){
  globalMode=enabled
  $('global').setAttribute('aria-checked',String(enabled))
  $('global').title=enabled?'切换回路径导航':'从个人目录开始，跨层排列文件夹'
}
async function toggleGlobal(enabled,replace=false){
  if(switching||enabled===globalMode)return
  remember()
  switching=true
  const previous=localView
  const here=enabled?snapshot():null
  ticket++
  let s
  try{
    const target=enabled?'~':previous?.root||activeRoot
    s=target?await api('select',{path:target}):await api('status')
  }finally{switching=false}
  if(enabled)localView=here
  setGlobal(enabled)
  addVisit(replace)
  gen=-1
  await sync(s,enabled?null:previous)
  if(enabled||!previous?.root)window.scrollTo(0,0)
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
  if(!root&&!activeRoot)return
  remember()
  switching=true
  ticket++
  let s
  try{s=await api(root?'select':'home',{path:root})}finally{switching=false}
  setGlobal(false)
  localView=null
  branches=[]
  addVisit()
  gen=-1
  await sync(s)
  window.scrollTo(0,0)
}
$('brand').onclick=$('swap').onclick=()=>select(null).catch(err)
$('refresh').onclick=async()=>{
  const generation=gen
  try{
    $('refresh').disabled=true
    const s=await api('refresh')
    if(!switching&&generation===gen)await sync({...s,generation,root:activeRoot})
  }catch(e){if(generation===gen){$('refresh').disabled=false;err(e)}}
}
function reset(){
  mainList.reset()
  $('manualCopy').close()
  $('menu').close()
  $('modal').close()
  ticket++;scope=globalMode?'global':'level';opened=[];data=null
}
function duration(seconds){
  const fields=[Math.floor(seconds/60)%60,seconds%60]
  if(seconds>=3600)fields.unshift(Math.floor(seconds/3600))
  return fields.map(n=>String(n).padStart(2,'0')).join(':')
}
function showProgress(s){
  const host=$('progress'), scan=s.indexing
  // Older local servers can still be finishing a first scan after an update.
  host.hidden=!scan&&!!s.ready
  if(host.hidden)return
  if(!scan&&cache){
    host.textContent=cache.savedAt?'上次排行 · '+savedTime()+' · 正在核对变更':'正在读取本机索引…'
    return
  }
  if(!$('scanTrack'))host.innerHTML=
    '<div class="scanInfo"><div><strong id="scanCount"></strong><span id="scanSpeed"></span><span id="scanTime"></span></div>'+
    '<div id="scanEstimate"></div></div>'+
    '<div id="scanTrack" role="progressbar" aria-label="索引进度"><span></span></div>'+
    '<div class="scanLocation"><span id="scanStage"></span><button id="scanFinder" class="finderPath" aria-label="在 Finder 中打开扫描目录"><span class="cut" dir="rtl"><bdi id="scanPath"></bdi></span>'+icon('finder')+'</button></div>'
  const rate=scan?.foldersPerSecond, pct=scan?.estimatedPercent, eta=scan?.remainingSeconds
  const track=$('scanTrack')
  $('scanCount').textContent=(reasons[cache?.reason]?reasons[cache.reason]+' · ':'')+'已扫描 '+s.progress.toLocaleString()+' 个目录'
  $('scanSpeed').textContent=rate==null?'':rate.toLocaleString(undefined,{maximumFractionDigits:rate<1?1:0})+' 个/秒'
  $('scanTime').textContent=scan?'已用 '+duration(scan.elapsed):''
  const estimate=pct!=null?'约 '+pct+'%'+(eta!=null?' · 还需约 '+duration(eta):''):
    scan?.directory&&scan.previousFolders?'已达到上次目录数':''
  $('scanEstimate').textContent=estimate
  $('scanEstimate').title=scan?.previousFolders?'上次扫描共 '+scan.previousFolders.toLocaleString()+' 个目录':''
  if(pct!=null)track.setAttribute('aria-valuenow',pct)
  else track.removeAttribute('aria-valuenow')
  track.setAttribute('aria-valuetext',estimate||$('scanCount').textContent)
  track.firstChild.style.width=pct!=null?pct+'%':''
  const waiting=rate===0&&scan.elapsed>=5
  track.classList.toggle('waiting',waiting)
  $('scanStage').textContent=!scan?'旧版服务，请重启 YADC':!scan.directory?'正在汇总':waiting?'等待读取':'正在扫描'
  const target=$('scanFinder')
  target.hidden=!scan?.directory
  if(!target.hidden&&!target.matches(':active')){
    $('scanPath').textContent=scan.directory
    target.dataset.finder=encodeURIComponent(scan.directory)
    target.title='在 Finder 中打开 · '+scan.directory
  }
}
async function sync(s,restore=null){
  if(gen!==s.generation){
    if(gen>=0){
      setGlobal(false);branches=[];localView=null
      addVisit(true)
    }else if(position<0)addVisit(true)
    restorePosition=null
    reset();gen=s.generation;path=activeRoot=s.root
    if(restore?.root===activeRoot&&activeRoot)applyView(restore)
    $('swap').hidden=$('refresh').hidden=!path
    if(!path){cold=false;home(s);$('activity').textContent='本机只读';return}
    $('main').innerHTML='<div id="summary"><h1>'+esc(globalMode?'全局排行':name(path))+'</h1></div>'+
      '<div id="progress" hidden></div><div id="tabs"></div><div id="tools"></div><div id="mainList" class="initial"></div>'
  }
  if(!s.root)return
  cold=!s.ready
  cache=s.cache||null
  scanning=!!s.busy
  $('refresh').disabled=scanning
  $('activity').textContent=replaying()?'核对变更':cold?'索引中':s.indexing?'重新扫描中':scanning?'更新中':data?.watching?'自动更新':'本机只读'
  showProgress(s)
  if(!s.ready&&!s.partial)return
  if(!data||data.version!==s.version)await load(!!data)
}
async function poll(){
  if(polling||switching||loading)return
  polling=true
  try{
    const old=ticket
    const s=await api('status')
    if(!switching&&ticket===old&&(s.root||gen!==s.generation))await sync(s)
  }catch(e){$('activity').textContent='连接中断';if($('progress'))$('progress').hidden=true;err(e)}
  finally{polling=false}
}
async function load(background=false){
  const id=background?ticket:++ticket
  if(!background)loading=id
  try{
    const params=flat()?{path:activeRoot,scope:'open',foldersOnly:true,opened:branchPaths()}:{path,scope,opened}
    const result=await api('page',{...params,...mainList.params()})
    if(id!==ticket)return
    data=result
    render()
    restoreScroll()
    const frame=stack.at(-1)
    if(frame?.row.folder&&frame.list.page?.version!==result.version)await readPreview()
    if(!scanning)$('activity').textContent=data.watching?'自动更新':'手动刷新'
  }catch(e){
    if(id!==ticket)return
    if(path!==activeRoot){
      if(cold&&restorePosition)return
      restorePosition=null
      path=activeRoot;scope='level';mainList.reset();toast('目录暂时无法读取，已返回扫描位置')
      return load()
    }
    throw e
  }finally{if(loading===id)loading=0}
}
function tabs(){
  const tab=['level','open','all','global'].includes(scope)?'list':scope
  const n=data.review
  return '<nav>'+[['list','排行'],['marked','标记 '+n.marked.length],['skipped','跳过 '+n.skipped.length],['history','巡检']].map(([id,str])=>'<button class="'+(tab===id?'active':'')+'" data-scope="'+(id==='list'?(globalMode?'global':'level'):id)+'">'+str+'</button>').join('')+'</nav>'
}
function globalTools(){
  const toggle='<label class="showParents"><input type="checkbox" id="showParents">显示已展开的父级</label>'
  if(!branches.length)return '<div class="branchbar"><small>点目录展开，点「…」预览</small>'+toggle+'</div>'
  const chips=branchPaths().map((p,i)=>'<button data-fold="'+i+'" title="收起 '+esc(p)+'">'+icon('undo')+'<span class="cut">'+esc(p.slice(activeRoot.length+1))+'</span></button>')
  const open=$('branches')?.open?' open':''
  return '<div class="branchbar"><details id="branches"'+open+'><summary>已展开 '+branches.length+' 个</summary><div class="chips">'+chips.join('')+'</div></details><button data-collapse>全部收起</button>'+toggle+'</div>'
}
// Keep a quiet marker near each folder's former position. Only real rows
// participate in ranking, page limits, totals, selection and host context.
function withParents(page,logical,query){
  const {rows,root}=page
  const visible=new Set(rows.map(r=>r.path))
  const skipped=new Set(page.review.skipped)
  const firstChild=new Map()
  for(const row of rows){
    for(let p=parent(row.path);p!==root&&p!=='/'&&!firstChild.has(p);p=parent(p)){
      firstChild.set(p,row)
    }
  }
  const markers=[]
  for(const b of branches){
    if(visible.has(b.path))continue
    const child=firstChild.get(b.path)
    if(query&&!child)continue
    let p=b.path
    while(p!==root&&p!=='/'&&!skipped.has(p))p=parent(p)
    if(skipped.has(p))continue
    // A jump from the marked list can open ancestors without a prior size.
    const metric=logical?'logical':'disk'
    const amount=Math.max(b.ranked?.[metric]??0,child?.ranked[metric]??0)
    markers.push({path:b.path,amount,expanded:true})
  }
  const compare=(a,b)=>b.amount-a.amount||(a.path<b.path?-1:a.path>b.path?1:0)
  markers.sort(compare)
  const result=[]
  let i=0
  for(const row of rows){
    const item={path:row.path,amount:row.pending?-1:logical?row.ranked.logical:row.ranked.disk}
    while(i<markers.length&&compare(markers[i],item)<0)result.push(markers[i++])
    result.push(row)
  }
  return result.concat(markers.slice(i))
}
function parentHTML(path){
  const label=path.slice(activeRoot.length+1)
  return '<div class="parentRow"><button data-branch aria-expanded="true" title="收起 '+esc(label)+'" aria-label="收起已展开的父级 '+esc(label)+'">'+
    icon('down')+icon('folder')+'<span class="cut" dir="rtl"><bdi>'+esc(label)+'</bdi></span><small>已展开</small></button></div>'
}
function region(id,html){
  const node=typeof id==='string'?$(id):id
  if(node.sourceHTML!==html){node.innerHTML=html;node.sourceHTML=html}
}
// Each mounted list owns its filter, sort order, checked paths and scroll position.
// A preview frame never borrows row indexes or the selection from the page behind it.
class PathList {
  constructor(id, enter, reload, logical=false){
    this.id=id
    this.enter=enter
    this.reload=reload
    this.logical=logical
    this.selected=new Set()
    this.reset()
  }
  reset(){
    clearTimeout(this.timer)
    this.selected.clear()
    this.multi=false
    this.limit=100
    this.query=''
    this.scrollTop=0
  }
  get root(){return $(this.id)}
  get mounted(){return this.root?.view===this}
  get preview(){return this.id==='previewList'}
  get global(){return !this.preview&&flat()}
  get ranked(){return this.global||(this.preview&&globalMode)}
  amount(size){return this.logical?size.logical:size.disk}
  params(){return {logical:this.logical,query:this.query,limit:this.limit}}
  mount(){
    const root=this.root
    root.view=this
    const prefix=this.preview?'preview-':''
    root.innerHTML='<div class="toolbar flex"><input id="'+prefix+'search" type="search" placeholder="筛选路径" aria-label="筛选路径"><span class="grow"></span>'+
      '<select id="'+prefix+'metric" aria-label="排序依据"><option value="disk">磁盘占用 ↓</option><option value="logical">逻辑大小 ↓</option></select>'+
      '<button class="icon multi" aria-label="多选" title="多选" data-multi>'+icon('check')+'</button></div>'+
      '<div class="batch" id="'+prefix+'batch"></div><div class="contents"><div class="items" id="'+prefix+'items"></div><div class="tail" id="'+prefix+'tail"></div></div>'
    this.search=root.querySelector('input')
    this.metric=root.querySelector('select')
    this.contents=root.querySelector('.contents')
    this.items=root.querySelector('.items')
    this.batch=root.querySelector('.batch')
    this.tail=root.querySelector('.tail')
    root.oninput=e=>{
      if(e.target!==this.search)return
      this.query=e.target.value
      this.limit=100
      clearTimeout(this.timer)
      this.timer=setTimeout(()=>{if(this.mounted)this.reload().catch(err)},160)
    }
    root.onchange=e=>{
      if(e.target!==this.metric)return
      this.logical=e.target.value==='logical'
      this.reload().catch(err)
    }
    root.onclick=e=>{
      const button=e.target.closest('button,[data-check]')
      if(!button)return
      e.stopPropagation()
      this.click(button).catch(err)
    }
    root.oncontextmenu=e=>{
      const item=e.target.closest('.item')
      if(!item)return
      e.preventDefault()
      rowMenu(this,item.row,item,e)
    }
  }
  show(page,empty='没有可显示的项目'){
    this.page=page
    this.marked=new Set(page.review.marked)
    this.skipped=new Set(page.review.skipped)
    this.ancestors=new Set()
    for(const item of this.skipped){
      for(let p=parent(item);p!==page.root&&p!=='/';p=parent(p))this.ancestors.add(p)
    }
    if(!this.query&&!page.partial&&page.rows.length===page.count&&this.selected.size){
      const current=new Set(page.rows.map(r=>r.path))
      for(const p of this.selected)if(!current.has(p))this.selected.delete(p)
    }
    const mount=!this.mounted
    if(mount)this.mount()
    if(this.search.value!==this.query)this.search.value=this.query
    this.metric.value=this.logical?'logical':'disk'
    this.draw()
    const {rows,count}=page
    let html=rows.length?'':'<div class="empty">'+esc(this.query?'没有匹配的项目':empty)+'</div>'
    if(count>rows.length){
      html+=this.global||this.limit<5000?'<button class="full" data-more>继续显示 · 共 '+count.toLocaleString()+' 项</button>':'<p>显示前 5,000 项，请用筛选路径缩小范围。</p>'
    }
    if(!this.preview)html+='<p class="pair"><span>'+count.toLocaleString()+(this.global?' 个文件夹':' 项')+'</span><span>可用 '+bytes(page.free)+'</span></p>'
    region(this.tail,html)
    if(mount)this.contents.scrollTop=this.scrollTop
  }
  status(p){
    const skipped=this.skipped.has(p)
    let inherited=false
    for(let dir=parent(p);dir!==this.page.root&&dir!=='/';dir=parent(dir)){
      if(this.skipped.has(dir)){inherited=true;break}
    }
    return {marked:this.marked.has(p),skipped,inherited,canMark:!skipped&&!inherited&&!this.ancestors.has(p)}
  }
  batchHTML(){
    if(!this.multi)return ''
    const paths=[...this.selected],states=paths.map(p=>this.status(p))
    const action=(op,text)=>'<button data-bulk="'+op+'">'+text+'</button>'
    let html='<strong>已选 '+paths.length+'</strong>'
    if(paths.length){
      html+=action('copy','复制路径')
      if(states.some(s=>s.canMark&&!s.marked))html+=action('mark','标记')
      else if(states.some(s=>s.marked))html+=action('unmark','取消标记')
      if(states.some(s=>!s.skipped&&!s.inherited))html+=action('skip','跳过')
      if(states.some(s=>s.skipped))html+=action('restore','恢复')
    }
    return html+action('cancel','取消')
  }
  rowHTML(r){
    const {marked,skipped,inherited,canMark}=this.status(r.path)
    const amount=this.amount(r.ranked), extra=parent(r.path)!==this.page.here.path?parent(r.path).replace(this.page.root+'/',''):''
    const fold=this.global&&extra?'返回上一级，收起 '+parent(r.path).slice(this.page.root.length+1):''
    const action=this.global?(r.pending||!r.hasChildren?'查看内容':'展开')+' · ':''
    const checked=this.selected.has(r.path)
    const head=this.multi?'<input data-check type="checkbox" aria-label="选择 '+esc(name(r.path))+'" '+(checked?'checked':'')+'>':this.ranked?'<span class="rank"></span>':''
    const label=marked?'取消标记':'标记'
    const blocked=this.preview&&r.folder&&this.page.here.pending
    const nameHTML=esc(title(r.path))+(r.size.errors?' <span class="warn">!</span>':'')
    const size=r.cloudOnly?'<small>云端未读</small>':r.pending?'<small>统计中</small>':'<b>'+bytes(amount)+'</b>'
    let tools=''
    if(!this.multi){
      if(fold)tools+='<button class="icon fold" data-parent aria-label="'+esc(fold)+'" title="'+esc(fold)+'">'+icon('undo')+'</button>'
      else if(this.global&&branches.length)tools+='<span class="icon fold-space" aria-hidden="true">'+icon('undo')+'</span>'
      if(skipped)tools+='<button class="icon fold" data-restore title="恢复到排行" aria-label="恢复 '+esc(name(r.path))+'">'+icon('undo')+'</button>'
      else if(!inherited)tools+='<button class="icon '+(marked?'marked':'')+'" data-mark title="'+(canMark?label:'包含已跳过的项目')+'" aria-label="'+label+' '+esc(name(r.path))+'" '+(!canMark?'disabled':'')+'>'+icon('mark')+'</button>'
    }
    return '<div class="item'+(checked?' chosen':'')+'">'+head+
      '<button class="entry" data-enter title="'+esc(action+r.path)+'" '+(blocked&&!this.multi?'disabled':'')+'>'+icon(r.folder?'folder':'file')+
      '<div class="grow"><div class="pair"><strong class="cut">'+nameHTML+'</strong>'+size+'</div>'+
      (extra?'<small class="cut" dir="rtl"><bdi>'+esc(extra)+'</bdi></small>':'')+
      (this.preview&&(skipped||inherited)?'<small>'+(skipped?'已跳过':'上级已跳过')+'</small>':'')+
      (amount!==this.amount(r.size)?'<small>总计 '+bytes(this.amount(r.size))+'</small>':'')+
      (r.pending?'<div class="bar"></div>':bar(amount,this.amount(this.page.rows[0].ranked)))+'</div></button>'+tools+
      '<button class="icon more" data-menu aria-haspopup="dialog" aria-label="更多操作 '+esc(name(r.path))+'" title="更多操作">'+icon('more')+'</button></div>'
  }
  draw(){
    this.root.querySelector('[data-multi]').setAttribute('aria-pressed',String(this.multi))
    region(this.batch,this.batchHTML())
    const old=new Map([...this.items.children].map(el=>[el.row.path,el]))
    const template=document.createElement('template')
    let cursor=this.items.firstElementChild
    const rows=this.global&&showParents&&branches.length?withParents(this.page,this.logical,this.query):this.page.rows
    let rank=0
    rows.forEach(row=>{
      const html=row.expanded?parentHTML(row.path):this.rowHTML(row)
      let el=old.get(row.path)
      if(!el||el.sourceHTML!==html){
        template.innerHTML=html
        const next=template.content.firstElementChild
        next.sourceHTML=html
        if(el){
          const focused=el.contains(document.activeElement)?document.activeElement:null
          if(el===cursor)cursor=next
          el.replaceWith(next)
          if(focused){
            const target=focused.hasAttribute('data-menu')?'[data-menu]':focused.hasAttribute('data-mark')?'[data-mark]':'[data-check]'
            const control=next.querySelector(target)||next.querySelector('[data-enter],[data-branch]')
            control.focus({preventScroll:true})
          }
        }
        el=next
      }
      el.row=row
      old.delete(row.path)
      if(!row.expanded){
        const i=rank++
        if(el.dataset.id!==String(i)){
          el.dataset.id=i
          const number=el.querySelector('.rank')
          if(number)number.textContent=i+1
        }
      }
      if(el!==cursor)this.items.insertBefore(el,cursor)
      cursor=el.nextElementSibling
    })
    old.forEach(el=>el.remove())
  }
  select(p){
    if(this.selected.has(p))this.selected.delete(p)
    else this.selected.add(p)
    this.multi=true
    this.draw()
  }
  cancel(){
    this.selected.clear()
    this.multi=false
    if(this.mounted)this.draw()
  }
  async apply(op,paths){
    if(this.saving)return
    if(op==='copy')return copy(paths.join('\n'))
    if(op==='cancel')return this.cancel()
    const action=op==='mark'||op==='unmark'?'mark':'skip'
    const enabled=op==='skip'||op==='mark'
    const targets=paths.filter(path=>{
      const s=this.status(path)
      if(action==='mark')return enabled?s.canMark&&!s.marked:s.marked
      return enabled?!s.skipped&&!s.inherited:s.skipped
    })
    if(!targets.length)return
    this.saving=true
    const generation=gen
    try{
      await api(action,{paths:targets,enabled})
      if(gen!==generation)return
      for(const p of paths)this.selected.delete(p)
      if(!this.selected.size)this.multi=false
      await load()
    }finally{this.saving=false}
  }
  async click(button){
    const a=button.dataset
    if('multi'in a){
      if(this.multi)return this.cancel()
      this.multi=true
      return this.draw()
    }
    if('bulk'in a)return this.apply(a.bulk,[...this.selected])
    if('more'in a){this.limit+=100;return this.reload()}
    if('branch'in a)return foldBranch(button.closest('.parentRow').row.path)
    const r=button.closest('.item')?.row
    if(!r)return
    if('parent'in a)return foldBranch(parent(r.path))
    if('menu'in a)return rowMenu(this,r,button)
    if('check'in a||('enter'in a&&this.multi))return this.select(r.path)
    if('enter'in a)return this.enter(r)
    if('mark'in a)return this.apply(this.marked.has(r.path)?'unmark':'mark',[r.path])
    if('restore'in a)return this.apply('restore',[r.path])
  }
}
const mainList=new PathList('mainList',openMainRow,load)

function pathHeader(row,location,heading,logical,{partial=false,count,details=false}={}){
  const amount=bytes(logical?row.size.logical:row.size.disk)
  const alt=logical?'占用 '+bytes(row.size.disk):'逻辑 '+bytes(row.size.logical)
  const meta=[]
  if(!partial&&!row.cloudOnly){
    if(!row.pending)meta.push(alt)
    if(count!=null)meta.push(count.toLocaleString()+' 项')
    else if(details)meta.push(row.size.files.toLocaleString()+' 个文件')
    if(row.size.errors){
      const warn=row.size.errors+' 处未读'
      meta.push(details?'<button data-detail class="warn">'+warn+'</button>':'<span class="warn">'+warn+'</span>')
    }
  }
  return '<div class="crumb flex">'+location+'</div>'+
    '<div class="pair"><h1 class="cut" title="'+esc(heading)+'">'+esc(heading)+'</h1><div class="metric">'+
    (partial&&row.path===activeRoot?(replaying()?'<small>上次 </small>':'<small>已统计 </small>'):'')+(row.cloudOnly?'云端未读':row.pending?'统计中':amount)+'</div></div>'+
    '<div class="stats flex">'+meta.join('<i>·</i>')+'</div>'
}
function render(){
  const focus=document.activeElement?.id,prev=$(focus),old=prev?.value
  const {here:r,review:v,root}=data
  const t=globalMode?'全局排行':path===root?(root===rootData?'整个数据卷':name(root)):title(path)
  const back=path!==root?'<button aria-label="上一级" data-up>'+icon('up')+'<span class="cut">'+esc(name(parent(path)))+'</span></button>':''
  const location=globalMode?pathLabel(root,true,true):back+pathLabel(path,opensFolder(r))
  let html=pathHeader(r,location+'<button data-detail>空间构成</button>',t,mainList.logical,{partial:data.partial,details:true})
  $('mainList').classList.remove('initial')
  $('mainList').hidden=scope==='history'
  region('summary',html)
  region('tabs',tabs())
  html=''
  if(scope==='history'){
    html=historyPanel()
    region('tools',html)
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
    if(flat())$('showParents').checked=showParents
    mainList.show(data,scope==='marked'?'点书签标记需要核对的项目':scope==='skipped'?'还没有跳过的项目':'没有可显示的项目')
  }
  if(focus&&$(focus)&&prev!==$(focus)&&['threshold','goal'].includes(focus)){
    $(focus).value=old;$(focus).focus({preventScroll:true})
  }
}

function historyPanel(){
  const hist=data.history, [a,b]=hist
  let h='<h2>巡检范围</h2>'+pathLabel(data.root)+'<div class="smallbox"><div class="pair">可用空间警戒线 GB<input id="threshold" type="number" min="1" value="'+(a?.threshold||100)+'"></div><button class="textLink" data-record '+(data.partial?'disabled':'')+'>'+(data.partial?'扫描完成后可记录':'记录当前用量')+'</button></div>'
  if(a&&b){
    h+=pair('与上次相比 · 可用空间',bytes(a.free-b.free))
    const growth=Object.keys(a.largest).filter(k=>a.largest[k]>b.largest[k]).sort((x,y)=>a.largest[y]-b.largest[y]-a.largest[x]+b.largest[x])
    h+=growth.slice(0,5).map(k=>pair(k,'+'+bytes(a.largest[k]-b.largest[k]))).join('')
  }
  return h+'<p>只记录用量和前 20 项。</p>'+hist.map(x=>'<div class="smallbox">'+new Date((x.date+978307200)*1000).toLocaleString()+(x.free<x.threshold*1e9?' · 低于警戒线':'')+pair('可用',bytes(x.free))+pair('已扫描',bytes(x.size.disk))+'<small>'+x.size.errors+' 处未读</small></div>').join('')
}
function indexDetail(){
  if(!cache)return ''
  const mode=cache.state==='restored'?'已恢复 · 补扫 '+cache.replayedFolders.toLocaleString()+' 个目录':
    replaying()?'正在核对变更':cache.state==='loading'?'读取中':'全量扫描 · '+(reasons[cache.reason]||'重建索引')
  return '<h2>本机索引</h2>'+pair('扫描方式',mode)+
    (cache.savedAt?pair('保存时间',savedTime())+pair('此位置的压缩索引',bytes(cache.bytes)):'')+
    (cache.writeError?'<p>本次未保存 · '+(reasons[cache.writeError]||'无法写入缓存')+'</p>':'')
}
function detail(){
  const d=data
  const diff=d.capacity-d.free-Object.values(d.volumes).reduce((a,b)=>a+b,0)-d.rootSize.disk
  sheet('<h1>磁盘空间构成</h1>'+bar(d.capacity-d.free,d.capacity,'capacity')+pair('容量',bytes(d.capacity))+pair('可用',bytes(d.free))+Object.entries(d.volumes).map(([k,n])=>pair(k,bytes(n))).join('')+pair('扫描范围',bytes(d.rootSize.disk))+pair('其他数据与差额',bytes(diff))+
    '<p>包含扫描范围以外的数据、快照、权限缺口和文件系统开销。APFS 共享块可能重复估算，差额不能当作可释放量。</p><h2>本层</h2>'+pair('逻辑大小',bytes(d.here.size.logical))+pair('磁盘占用',bytes(d.here.size.disk))+pair('压缩标记',d.here.size.compressed+' 个文件')+
    (d.root===rootData?'<h2>数据卷主要目录</h2>'+d.primary.map(r=>'<div class="pair">'+pathLabel(r.path)+'<b>'+bytes(r.size.disk)+'</b></div>').join(''):'')+
    indexDetail()+'<h2>未完整读取 · '+d.rootSize.errors+' 处</h2>'+d.examples.map(p=>'<p>'+pathLabel(p)+'</p>').join('')+
    ((d.root===rootData||d.root==='/private/var')?'<p>历史临时文件可检查 /private/var/dirs_cleaner。没有权限时不估算其大小。</p>':''))
}
async function copy(text){
  try{await navigator.clipboard.writeText(text);toast('已复制路径')}
  catch{
    const dialog=$('manualCopy'),input=dialog.querySelector('textarea')
    input.value=text
    dialog.showModal()
    input.select()
  }
}
const menu=$('menu')
menu.onclose=()=>{if(!menu.open)menu.onclick=null}
function rowMenu(view,r,anchor,point){
  const {skipped,inherited,marked,canMark}=view.status(r.path)
  const option=(id,symbol,label,disabled=false)=>'<button data-do="'+id+'" '+(disabled?'disabled':'')+'>'+icon(symbol)+label+'</button>'
  menu.innerHTML='<strong class="cut">'+esc(name(r.path))+'</strong>'+
    option('preview',r.folder?'folder':'file',r.folder?'查看内容':'查看信息',view.preview&&r.folder&&view.page.here.pending)+
    option('finder','finder',opensFolder(r)?'在 Finder 中打开':'在 Finder 中显示')+
    option('copy','copy','复制路径')+
    option('multi','check',view.selected.has(r.path)?'取消选中':view.multi?'加入多选':'多选')+
    (inherited?'':'<hr>'+(skipped?'':option(marked?'unmark':'mark','mark',marked?'取消标记':'标记',!canMark))+
    option(skipped?'restore':'skip',skipped?'undo':'skip',skipped?'恢复到排行':'跳过'))
  const rect=anchor.getBoundingClientRect()
  menu.showModal()
  const x=point?point.clientX:rect.right-menu.offsetWidth
  const y=point?point.clientY:rect.bottom+4
  menu.style.left=Math.max(6,Math.min(innerWidth-menu.offsetWidth-6,x))+'px'
  menu.style.top=Math.max(6,Math.min(innerHeight-menu.offsetHeight-6,y+menu.offsetHeight>innerHeight-6?(point?y:rect.top)-menu.offsetHeight-4:y))+'px'
  menu.onclick=async e=>{
    const button=e.target.closest('[data-do]')
    if(!button){if(e.target===menu)menu.close();return}
    const op=button.dataset.do
    menu.close()
    if(!view.mounted)return
    try{
      if(op==='preview')return await inspect(r)
      if(op==='finder')return await api('finder',{path:r.path})
      if(op==='multi')return view.select(r.path)
      await view.apply(op,[r.path])
    }catch(error){err(error)}
  }
}
const stack=[],ahead=[]
function previewHead(row,count){
  const back='<button data-prev aria-label="预览后退" title="后退" '+(stack.length>1?'':'disabled')+'>'+icon('left')+'</button>'+
    '<button data-next aria-label="预览前进" title="前进" '+(ahead.length?'':'disabled')+'>'+icon('right')+'</button>'
  const location=back+pathLabel(row.path,opensFolder(row))+'<button data-copy-folder aria-label="复制路径" title="复制路径">'+icon('copy')+'</button>'
  return pathHeader(row,location,title(row.path),stack.at(-1).list.logical,{count})
}
async function readPreview(){
  const frame=stack.at(-1)
  if(!frame||!frame.row.folder||!$('modal').open)return
  const id=++previewID
  const {row,list}=frame
  try{
    const p=await api('page',{path:row.path,scope:'level',preview:true,...list.params()})
    if(id!==previewID||!$('modal').open||frame!==stack.at(-1))return
    region('previewHeader',previewHead(p.here,p.count))
    list.show(p,p.here.cloudOnly?'此目录仅在云端，未读取内容':p.here.size.errors?'无法读取此文件夹':'此文件夹为空')
  }catch(e){
    if(id!==previewID||!$('modal').open)return
    $('previewList').innerHTML='<p>'+esc(e.message)+'</p>'
    $('previewList').view=null
  }
}
function showFrame(){
  previewID++
  const {row,list}=stack.at(-1)
  sheet('<div id="previewHeader">'+previewHead(row)+'</div>'+(row.folder?'<div id="previewList"><p>正在读取…</p></div>':''))
  if(!row.folder)return
  if(list.page){
    region('previewHeader',previewHead(list.page.here,list.page.count))
    list.show(list.page)
  }
  return readPreview()
}
function savePreview(){
  const previous=stack.at(-1)?.list
  if(previous?.mounted){
    previous.scrollTop=previous.contents.scrollTop
    clearTimeout(previous.timer)
  }
  return previous
}
function previewTravel(step){
  if(step<0?stack.length<2:!ahead.length)return
  savePreview()
  if(step<0)ahead.push(stack.pop())
  else stack.push(ahead.pop())
  return showFrame()
}
function inspect(r){
  if(!$('modal').open)stack.length=0
  ahead.length=0
  const previous=savePreview()
  const list=new PathList('previewList',inspect,readPreview,previous?.logical??mainList.logical)
  stack.push({row:r,list})
  if(stack.length>historyLimit)stack.shift()
  return showFrame()
}
$('modal').onclose=()=>{
  if($('modal').open)return
  previewID++
  for(const frame of stack)clearTimeout(frame.list.timer)
  stack.length=ahead.length=0
  $('sheet').replaceChildren()
}
$('modal').oncancel=e=>{
  const list=stack.at(-1)?.list
  if(list?.multi){e.preventDefault();list.cancel()}
}
$('sheet').onclick=async e=>{
  const button=e.target.closest('button')
  if(!button||!stack.length)return
  const a=button.dataset
  try{
    if('copyFolder'in a)return copy(stack.at(-1).row.path)
    if('prev'in a||'next'in a)await previewTravel('prev'in a?-1:1)
  }catch(error){err(error)}
}
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&mainList.multi&&!document.querySelector('dialog[open]'))mainList.cancel()
  if(e.defaultPrevented||e.isComposing||e.target.closest('input,textarea,select,[contenteditable]'))return
  const keys=e.metaKey&&!e.altKey?['BracketLeft','BracketRight']:e.altKey&&!e.metaKey?['ArrowLeft','ArrowRight']:[]
  if(e.shiftKey||e.ctrlKey||!keys.includes(e.code)||menu.open||$('manualCopy').open)return
  const step=e.code===keys[0]?-1:1
  if($('modal').open){
    if(!stack.length)return
    e.preventDefault()
    previewTravel(step)
  }else if(trail[position+step]){
    e.preventDefault()
    travel(step)
  }
})
function openDir(p){
  return navigate(()=>{
    path=p;scope='level';opened=[]
    mainList.reset()
    window.scrollTo(0,0)
  })
}
function foldBranch(base){
  if(!flat()||base===activeRoot||!branches.some(b=>b.path===base))return
  return navigate(()=>{
    branches=branches.filter(b=>!below(b.path,base))
    mainList.reset()
  })
}
function openMainRow(r){
  if(!r.folder||r.pending||scope==='skipped')return inspect(r)
  if(flat()){
    if(r.hasChildren===false)return inspect(r)
    if(!branches.some(b=>b.path===r.path))return navigate(()=>{
      branches.push({path:r.path,ranked:r.ranked});mainList.query=''
    })
    return
  }
  if(globalMode){
    return navigate(()=>{
      let ancestor=parent(r.path)
      while(ancestor!==activeRoot&&ancestor!=='/'){
        if(!branches.some(b=>b.path===ancestor))branches.push({path:ancestor})
        ancestor=parent(ancestor)
      }
      scope='global';mainList.reset()
    })
  }
  if(scope==='open'&&r.size.files)return navigate(()=>opened.push(r.path))
  return openDir(r.path)
}
async function click(b){
  const a=b.dataset
  if('loc'in a)return select(locations[a.loc][3])
  if('detail'in a)return detail()
  if('up'in a)return openDir(parent(path))
  if('scope'in a){
    if(a.scope!==scope)return navigate(()=>{mainList.reset();scope=a.scope})
    return
  }
  if('fold'in a)return foldBranch(branches[Number(a.fold)]?.path)
  if('collapse'in a)return navigate(()=>{if(flat())branches=[];else opened=[];mainList.reset()})
  if('reset'in a){await api('reset');return load()}
  if('record'in a){await api('record',{threshold:Number($('threshold').value)});await load();return toast('已记录')}
}
$('main').onclick=e=>{const b=e.target.closest('button');if(b)click(b).catch(err)}
$('main').onchange=async e=>{
  try{
    if(e.target.id==='showParents'&&flat()){
      showParents=e.target.checked
      try{localStorage.setItem('yadc.showParents',showParents?'1':'0')}catch{}
      mainList.draw()
      return
    }
    if(e.target.id==='goal'){await api('goal',{goal:Number(e.target.value)});await load()}
  }catch(error){err(error)}
}

window.addEventListener('hashchange',()=>{
  if(trail.some(item=>item.id===history.state?.yadc))return
  if(!location.hash||location.hash==='#global')toggleGlobal(location.hash==='#global',true).catch(err)
})
if(location.hash==='#global')toggleGlobal(true,true).catch(err)
else poll()
async function tick(){
  if(!document.hidden)await poll()
  setTimeout(tick,cold?(cache?.state==='loading'?120:550):scanning?1000:2300)
}
setTimeout(tick,180)
document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll()})
