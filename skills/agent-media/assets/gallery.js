'use strict';

function language(fragment, fallback) {
 const requested = new URLSearchParams(fragment.slice(1)).get('lang');
 if (requested === 'en' || requested === 'zh') return requested;
 return /^zh(?:-|$)/i.test(fallback) ? 'zh' : 'en';
}
let lang = language(location.hash, navigator.language);
const t = (en,zh) => lang === 'zh' ? zh : en;
const english = {
 '输出':'Output', '输入':'Input', '生成图片':'Generated image', 'Git 工作树':'Git worktree',
 '工作文件':'Working file', '硬链接':'Hard link', 'Git 项目':'Git project',
 '记录或数据库':'Log or database', '未知文件类型':'Unknown file type', '锁定文件':'Locked file',
 '归档会话':'Archived session', '会话记录':'Chat history', '会话只读':'Read-only session',
 '只读模式':'Read-only mode', '清单无效':'Invalid selection', '请重新核对清单':'Review your selection again.',
 '未知操作':'Unknown action', '请求无效':'Invalid request', '清单大小不合法':'Invalid selection size',
 '缺少清单':'Missing selection', '请指定互不重复的文件 ID':'Select each file only once.',
 '清单已过期或不在本次范围内，请重新扫描':'The selection is out of date or out of scope. Rescan to continue.',
 '含只读或已变更项目，请重新核对':'Some files changed or are read-only. Review your selection again.',
 '确认码与清单不符':'The confirmation code does not match the selection.',
 '请先安装 Send2Trash，未移动文件':'Install Send2Trash first. No files were moved.',
 '无法核对文件占用，未移动文件':'Could not verify whether files are in use. No files were moved.',
 '文件已变更或受保护':'Changed or protected', '正在使用':'In use',
 '原路径仍有文件':'A file still exists at this path', '系统未移入废纸篓':'The system could not move this file to Trash.'
};
const warnings = {
 missing_roots:['Missing folders','目录不存在'], unsafe_roots:['Protected folders skipped','跳过受保护目录'],
 unreadable:['Unreadable paths','路径不可读'], oversized_lines:['Oversized lines skipped','跳过过长的记录'],
 session_read_errors:['Unreadable sessions','会话读取失败'], hash_skipped:['Skipped hash checks','跳过哈希核对']
};
const label = value => lang==='en' && Object.hasOwn(english,value) ? english[value] : value;
const fileName = r => lang==='en' && r.source==='session' ? r.name.replace(/^会话图片 · /,'Session image · ') : r.name;
const source = r => r.source==='session' ? t('Session','会话') : t('Workspace','工作区');
const agent = r => r.agent==='Custom' ? t('Custom','自选') : r.agent;
const number = n => n.toLocaleString('en-US');
const files = n => number(n)+t(n===1?' file':' files',' 个文件');
const $ = id=>document.getElementById(id);
const fmt = n=>n>=1e9?(n/1e9).toFixed(2)+' GB':n>=1e6?(n/1e6).toFixed(1)+' MB':n>=1e3?(n/1e3).toFixed(1)+' KB':n+' B';
const node=(tag,txt='',cls='')=>{const v=document.createElement(tag);v.className=cls;v.textContent=txt;return v};
const filters=['agent','source','kind','min','sort','query'],picked=new Map(),per=24;
let library,results=[],page=0,index=0,multi=false,scope=null,ticket='',busy=false;
let notice = ()=>'';
function message(makeText) {
 notice = makeText;
 $('status').textContent=makeText();
}
function localize(){
 lang=language(location.hash,navigator.language);
 document.title=t('Agent Storage Butler','Agent 空间管家');
 document.documentElement.lang=t('en','zh-CN');
 // Keep stable option values, so changing language never changes a filter.
 for(const el of document.querySelectorAll('[data-zh]')){
  el.dataset.en ??= el.textContent;
  el.textContent=t(el.dataset.en,el.dataset.zh);
 }
 for(const el of document.querySelectorAll('[data-zh-label]')){
  el.dataset.enLabel ??= el.getAttribute('aria-label');
  el.setAttribute('aria-label',t(el.dataset.enLabel,el.dataset.zhLabel));
 }
 const search=$('query');
 search.dataset.enPlaceholder ??= search.placeholder;
 search.placeholder=t(search.dataset.enPlaceholder,search.dataset.zhPlaceholder);
 $('language').textContent=t('EN','中');
 $('language').title=t('Switch to Chinese','切换到英文');
 $('language').setAttribute('aria-label',$('language').title);
 $('status').textContent=notice();
 if(library){
  describe();filter(false);
  if($('preview').open)preview(index);
  if($('confirm').open)updateAmount();
 }else{
  $('count').textContent=t('Loading…','正在读取…');
  $('multi').textContent=t('Select','多选');
 }
}
function describe(){
 $('mode').textContent=library.manage?t('Local · Manage','本机管理'):t('Local · Read only','本机只读');
 $('mode').classList.toggle('manage',library.manage);
 $('review').hidden=!library.manage;
 document.querySelector('option[value="duplicate"]').disabled=!library.duplicates;
 const s=library.summary,w=library.warnings;
 const extra=fmt(s.duplicate_extra_bytes);
 const duplicates=library.duplicates
  ?t('Duplicate groups: '+s.duplicate_groups+'. Extra copies: '+extra+'.','完整内容重复 '+s.duplicate_groups+' 组，额外副本 '+extra+'。')
  :t('Start with --duplicates to compare files.','启动时加 --duplicates 可查重。');
 const notes=Object.entries(w).map(([k,n])=>(warnings[k]?t(...warnings[k]):k)+' × '+n);
 $('foot').textContent=duplicates+t(' Sizes count each path. Hard links and shared blocks may use less disk space. Session images are read-only.',' 文件按路径统计，硬链接和共享数据块可能使实际占用更小。会话图片仅供查看。')+
  (notes.length?t(' Scan notes: ',' 扫描提示 ')+notes.join(' · '):'');
}
async function api(path,body){
 const request=body?{method:'POST',headers:{'Content-Type':'application/json','X-Library':'local'},body:JSON.stringify(body)}:{};
 const res=await fetch(path,request),data=await res.json();
 if(!res.ok)throw Error(data.error||'');
 return data
}
function failed(e){
 message(()=>label(e.message)||t('Operation failed.','操作失败。'))
}
async function load(refresh=false){
 if(busy)return;
 busy=true;$('refresh').disabled=true;
 try{
  if(refresh){message(()=>t('Checking original paths…','正在重新核对原路径…'));await api('refresh',{})}
  library=await api('index');
  const live=new Map(library.items.map(r=>[r.id,r]));
  let gone=0;
  for(const id of picked.keys()){
   if(!live.has(id)||live.get(id).locked){picked.delete(id);gone++}else picked.set(id,live.get(id))
  }
  describe();
  message(()=>gone?t('Removed changed items from the selection: '+gone,'有 '+gone+' 项发生变化，已移出选择。'):refresh?t('File list updated.','已按原路径更新列表。'):'');
  filter(false)
 }catch(e){failed(e)}finally{busy=false;$('refresh').disabled=false}
}
function filter(reset=true){
 if(!library)return;
 const q=$('query').value.trim().toLowerCase(),sort=$('sort').value;
 results=library.items.filter(r=>['agent','source','kind'].every(k=>!$(k).value||$(k).value===r[k])&&r.size>=Number($('min').value)&&
  (!q||(r.path+' '+r.name+' '+fileName(r)).toLowerCase().includes(q))&&
  (sort!=='duplicate'||r.duplicate)&&(!scope||scope(r)));
 if(sort==='name')results.sort((a,b)=>fileName(a).localeCompare(fileName(b)));
 if(sort==='modified')results.sort((a,b)=>b.modified-a.modified);
 if(sort==='duplicate')results.sort((a,b)=>b.size-a.size||a.duplicate.localeCompare(b.duplicate));
 const ws=results.filter(r=>r.source==='workspace');
 const sessions=results.length-ws.length;
 const count=$('count');
 count.replaceChildren();
 if(ws.length||!sessions){
  count.append(node('span',sessions?t('Workspace · '+files(ws.length),'工作区 '+files(ws.length)):files(ws.length)),
    node('em',fmt(ws.reduce((n,r)=>n+r.size,0))));
 }
 if(sessions)count.append(node('span',t(number(sessions)+(sessions===1?' session image':' session images'),'会话图片 '+number(sessions)+' 张')));
 for(const id of filters)$(id).classList.toggle('active',id==='query'?!!q:$(id).selectedIndex>0);
 if(reset)page=0;
 render()
}
function pageRows(){return results.slice(page*per,(page+1)*per)}
function sync(){
 $('multi').textContent=multi?t('Done','完成'):t('Select','多选');$('batch').hidden=!multi;
 const all=[...picked.values()],inside=results.filter(r=>picked.has(r.id)).length;
 $('selection').textContent=t(number(all.length)+' selected','已选 '+number(all.length)+' 项')+' · '+fmt(all.reduce((n,r)=>n+r.size,0))+(inside<all.length?t(' ('+(all.length-inside)+' hidden by filters)','（筛选外 '+(all.length-inside)+' 项）'):'');
 for(const id of ['review','clear','export'])$(id).disabled=!picked.size;
 const eligible=pageRows().filter(r=>!r.locked);
 $('pick').disabled=!eligible.length;
 $('pick').textContent=eligible.length&&eligible.every(r=>picked.has(r.id))?t('Deselect page','取消本页'):t('Select page','全选本页');
 for(const el of document.querySelectorAll('.entry')){
  const on=picked.has(el.dataset.key);
  el.classList.toggle('chosen',on);
  const button=el.querySelector('.pick');
  button.hidden=!multi;button.textContent=on?'✓':button.disabled?'−':'';
  button.setAttribute('aria-checked',String(on))
 }
}
function toggle(r){
 if(r.locked){message(()=>label(r.locked)+t('. This file cannot be selected.','，无法加入删除清单。'));return}
 multi=true;
 if(picked.has(r.id))picked.delete(r.id);else picked.set(r.id,r);
 sync()
}
function render(){
 const pages=Math.max(1,Math.ceil(results.length/per));page=Math.min(page,pages-1);
 $('page').textContent=(page+1)+' / '+pages;
 $('prev').disabled=page===0;$('next').disabled=page+1===pages;
 const grid=$('grid');grid.replaceChildren();
 if(!results.length){
  const empty=node('div',$('source').value==='session'?t('No session images found. Check your filters and the --sessions option.','当前没有匹配的会话图片。请检查筛选条件和 --sessions 选项。'):t('No matching files. Reset filters or rescan.','没有符合条件的文件。请重置筛选或重新扫描。'));empty.id='empty';grid.append(empty)
 }
 pageRows().forEach((r,i)=>{
  const entry=node('div','','entry'),card=node('button','','card'),frame=node('div','','frame');
  const name=fileName(r);
  entry.dataset.key=r.id;card.title=name;card.onclick=()=>multi&&!r.locked?toggle(r):preview(per*page+i);
  const ext=r.source==='session'?t('Image','图片'):r.name.split('.').pop().slice(-8).toUpperCase();
  if(r.kind==='image'||r.kind==='video'){
   const poster=r.kind==='video'&&ext==='MOV'&&library.ffmpeg;
   const img=node(r.kind==='image'||poster?'img':'video');
   if(img.tagName==='IMG'){img.loading='lazy';img.alt=name}else{img.muted=true;img.preload='metadata'}
   img.onerror=()=>img.replaceWith(node('span',ext));
   img.src=poster?'poster/'+r.id:'media/'+r.id+(r.kind==='video'?'#t=0.15':'');frame.append(img)
  }else frame.append(node('span',ext));
  frame.append(node('span',fmt(r.size),'tag'));
  const detail=node('small');
  detail.append(node('em',agent(r)),node('span',label(r.stage)),node('time',new Date(r.modified*1000).toLocaleDateString(t('en-US','zh-CN'),{month:'short',day:'numeric',year:'numeric'})));
  detail.title=source(r);
  card.append(frame,node('b',name),detail);
  if(r.duplicate||r.copies>1||r.locked)card.append(node('small',[r.duplicate?t(r.copies+' copies','同内容 '+r.copies+' 份'):r.copies>1?t(r.copies+' occurrences','出现 '+r.copies+' 次'):'',label(r.locked)].filter(Boolean).join('　')));
  const pick=node('button','','pick');pick.setAttribute('role','checkbox');pick.setAttribute('aria-label',t('Select ','选择 ')+name);
  pick.disabled=!!r.locked;pick.onclick=()=>toggle(r);entry.append(card,pick);grid.append(entry)
 });sync()
}
function stop(){for(const m of $('player').querySelectorAll('video,audio')){m.pause();m.removeAttribute('src');m.load()}$('player').replaceChildren()}
function preview(i,compatible=false){
 const r=results[i];if(!r)return;
 index=i;stop();
 $('title').textContent=fileName(r);
 $('info').textContent=[agent(r),source(r),label(r.stage),fmt(r.size),label(r.locked),r.thread,r.line?t('Line '+r.line,'第 '+r.line+' 行'):''].filter(Boolean).join('　·　');
 $('path').textContent=r.path;
 $('thread').hidden=!(r.agent==='Codex'&&r.thread&&r.stage!=='归档会话');
 if(!$('thread').hidden)$('thread').href='codex://threads/'+r.thread;
 $('back').disabled=!i;$('forward').disabled=i===results.length-1;
 $('compat').hidden=compatible||!library.ffmpeg||r.kind!=='video'||!r.name.toLowerCase().endsWith('.mov');
 $('choose').hidden=!!r.locked;$('choose').textContent=picked.has(r.id)?t('Deselect','取消选择'):t('Select','选中');
 $('same').hidden=!r.duplicate;
 if(['image','video','audio'].includes(r.kind)){
  const media=node(r.kind==='image'?'img':r.kind);
  media.controls=true;media.preload='metadata';
  const progress=node('p',compatible?t('Preparing a compatible preview locally…','正在本机生成兼容预览…'):t('Loading…','载入中…'));
  media.onerror=()=>{if(media.isConnected)$('player').textContent=t('Preview unavailable. Try a compatible preview or copy the path to open the original.','无法直接预览。可尝试兼容预览或复制路径查看原文件。')};
  media.onload=media.onloadedmetadata=()=>progress.remove();
  $('player').append(progress,media);media.src=(compatible?'compatible/':'media/')+r.id
 }else $('player').textContent=t('Use a local app to open this type of file.','请用本机应用查看此类型的文件。');
 if(!$('preview').open)$('preview').showModal()
}
function reset(next=null){
 scope=next;
 for(const id of filters)if(id==='query')$(id).value='';else $(id).selectedIndex=0;
 message(()=>'');filter()
}
$('preview').onclose=stop;$('close').onclick=()=>$('preview').close();
$('back').onclick=()=>preview(index-1);$('forward').onclick=()=>preview(index+1);
$('compat').onclick=()=>preview(index,true);
$('choose').onclick=()=>{toggle(results[index]);$('preview').close()};
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(results[index].path);$('info').textContent=t('File path copied.','已复制文件路径')}catch{$('info').textContent=t('Select and copy the path below.','请选中下方路径复制')}};
$('group').onclick=()=>{const r=results[index];$('preview').close();reset(x=>x.agent===r.agent&&x.source===r.source&&x.group===r.group);message(()=>t('Group · '+r.group+' · Reset to show all files','同一分组 · '+r.group+'　点击重置返回全部'))};
$('same').onclick=()=>{const h=results[index].duplicate;$('preview').close();reset(x=>x.duplicate===h);message(()=>t('Same SHA-256 hash · Reset to show all files','SHA-256 相同的文件　点击重置返回全部'))};
$('multi').onclick=()=>{multi=!multi;if(!multi)picked.clear();sync()};
$('pick').onclick=()=>{const a=pageRows().filter(r=>!r.locked),on=a.some(r=>!picked.has(r.id));for(const r of a)if(on)picked.set(r.id,r);else picked.delete(r.id);sync()};
$('clear').onclick=()=>{picked.clear();sync()};
$('export').onclick=()=>{
 const a=node('a');a.href=URL.createObjectURL(new Blob([JSON.stringify([...picked.values()],null,2)],{type:'application/json'}));
 a.download='agent-storage-butler-selection.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
 message(()=>t('The list contains local paths. Keep it private. No files moved.','清单包含本机路径，请妥善保管。原文件未移动。'))
};
let reviewed=[];
function updateAmount(){
 $('amount').textContent=files(reviewed.length)+' · '+fmt(reviewed.reduce((n,r)=>n+r.size,0));
}
$('review').onclick=async()=>{
 if(!library.manage||!picked.size||busy)return;
 $('review').disabled=true;
 try{
  const d=await api('review',{ids:[...picked.keys()]});
  ticket=d.ticket;$('targets').replaceChildren(...d.items.map(r=>node('p',r.path+'　'+fmt(r.size))));
  reviewed=d.items;updateAmount();
  $('confirm').showModal();$('cancel').focus()
 }catch(e){failed(e)}finally{$('review').disabled=!picked.size}
};
$('confirm').onclose=()=>{ticket='';reviewed=[];$('targets').replaceChildren()};
$('cancel').onclick=()=>$('confirm').close();
$('trash').onclick=async()=>{
 if(!library.manage||!ticket||!$('confirm').open||$('trash').disabled)return;
 $('trash').disabled=true;$('cancel').disabled=true;
 try{
  const d=await api('trash',{ticket});$('confirm').close();
  for(const id of d.moved)picked.delete(id);
  multi=!!picked.size;await load();
  message(()=>t('Moved to Trash: '+files(d.moved.length)+'. ','已移入废纸篓 '+d.moved.length+' 项。')+Object.entries(d.skipped).map(([id,why])=>(picked.get(id)?.name||id)+' · '+label(why)).join(t(', ','，')))
 }catch(e){$('confirm').close();failed(e)}finally{$('trash').disabled=false;$('cancel').disabled=false}
};
$('confirm').oncancel=e=>{if($('trash').disabled)e.preventDefault()};
for(const id of filters)$(id).oninput=()=>filter();
$('refresh').onclick=()=>load(true);$('reset').onclick=()=>reset();
$('next').onclick=()=>{page++;render()};$('prev').onclick=()=>{page--;render()};
window.addEventListener('focus',()=>{if(library&&!document.querySelector('dialog[open]'))load()});
$('language').onclick=()=>{location.hash='lang='+t('zh','en')};
window.addEventListener('hashchange',localize);
localize();
load();
