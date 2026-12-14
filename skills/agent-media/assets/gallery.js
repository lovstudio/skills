'use strict';
const $=id=>document.getElementById(id),fmt=n=>n>=1e9?(n/1e9).toFixed(2)+' GB':n>=1e6?(n/1e6).toFixed(1)+' MB':n>=1e3?(n/1e3).toFixed(1)+' KB':n+' B';
const source=r=>r.source==='session'?'会话':'工作区',number=n=>n.toLocaleString('en-US');
const node=(tag,txt='',cls='')=>{const v=document.createElement(tag);v.className=cls;v.textContent=txt;return v};
const filters=['agent','source','kind','min','sort','query'],picked=new Map(),per=24;
let library,results=[],page=0,index=0,multi=false,scope=null,ticket='',busy=false;
const message=s=>$('status').textContent=s;
async function api(path,body){
 const request=body?{method:'POST',headers:{'Content-Type':'application/json','X-Library':'local'},body:JSON.stringify(body)}:{};
 const res=await fetch(path,request),data=await res.json();
 if(!res.ok)throw Error(data.error||'操作失败');
 return data
}
async function load(refresh=false){
 if(busy)return;
 busy=true;$('refresh').disabled=true;
 try{
  if(refresh){message('正在重新核对原路径…');await api('refresh',{})}
  library=await api('index');
  const live=new Map(library.items.map(r=>[r.id,r]));
  let gone=0;
  for(const id of picked.keys()){
   if(!live.has(id)||live.get(id).locked){picked.delete(id);gone++}else picked.set(id,live.get(id))
  }
  $('mode').textContent=library.manage?'本机管理':'本机只读';
  $('review').hidden=!library.manage;
  document.querySelector('option[value="duplicate"]').disabled=!library.duplicates;
  const s=library.summary,w=library.warnings;
  $('foot').textContent=(library.duplicates?'完整内容重复 '+s.duplicate_groups+' 组，额外副本 '+fmt(s.duplicate_extra_bytes)+'。':'启动时加 --duplicates 可查重。')+' 文件按路径统计，硬链接和共享数据块可能使实际占用更小。会话图片仅供查看。'+
   (Object.keys(w).length?' 扫描提示 '+Object.entries(w).map(([k,n])=>k+' × '+n).join('，'):'');
  message(gone?'有 '+gone+' 项发生变化，已移出选择。':refresh?'已按原路径更新列表。':'');
  filter(false)
 }catch(e){message(e.message)}finally{busy=false;$('refresh').disabled=false}
}
function filter(reset=true){
 const q=$('query').value.trim().toLowerCase(),sort=$('sort').value;
 results=library.items.filter(r=>['agent','source','kind'].every(k=>!$(k).value||$(k).value===r[k])&&r.size>=Number($('min').value)&&
  (!q||(r.path+' '+r.name).toLowerCase().includes(q))&&
  (sort!=='duplicate'||r.duplicate)&&(!scope||scope(r)));
 if(sort==='name')results.sort((a,b)=>a.name.localeCompare(b.name));
 if(sort==='modified')results.sort((a,b)=>b.modified-a.modified);
 if(sort==='duplicate')results.sort((a,b)=>b.size-a.size||a.duplicate.localeCompare(b.duplicate));
 const ws=results.filter(r=>r.source==='workspace');
 $('count').textContent='共 '+number(results.length)+' 项　工作区 '+number(ws.length)+' · '+fmt(ws.reduce((n,r)=>n+r.size,0))+'　会话 '+number(results.length-ws.length);
 if(reset)page=0;
 render()
}
function pageRows(){return results.slice(page*per,(page+1)*per)}
function sync(){
 $('multi').textContent=multi?'完成':'多选';$('batch').hidden=!multi;
 const all=[...picked.values()],inside=results.filter(r=>picked.has(r.id)).length;
 $('selection').textContent='已选 '+all.length+' 项 · '+fmt(all.reduce((n,r)=>n+r.size,0))+(inside<all.length?'（筛选外 '+(all.length-inside)+' 项）':'');
 for(const id of ['review','clear','export'])$(id).disabled=!picked.size;
 const eligible=pageRows().filter(r=>!r.locked);
 $('pick').disabled=!eligible.length;
 $('pick').textContent=eligible.length&&eligible.every(r=>picked.has(r.id))?'取消本页':'全选本页';
 for(const el of document.querySelectorAll('.entry')){
  const on=picked.has(el.dataset.key);
  el.classList.toggle('chosen',on);
  const button=el.querySelector('.pick');
  button.hidden=!multi;button.textContent=on?'✓':button.disabled?'−':'';
  button.setAttribute('aria-checked',String(on))
 }
}
function toggle(r){
 if(r.locked){message(r.locked+'，无法加入删除清单。');return}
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
  const empty=node('div',$('source').value==='session'?'当前没有匹配的会话图片。请检查筛选条件和 --sessions 选项。':'没有符合条件的文件。请重置筛选或重新扫描。');empty.id='empty';grid.append(empty)
 }
 pageRows().forEach((r,i)=>{
  const entry=node('div','','entry'),card=node('button','','card'),frame=node('div','','frame');
  entry.dataset.key=r.id;card.title=r.name;card.onclick=()=>multi&&!r.locked?toggle(r):preview(per*page+i);
  const ext=r.name.split('.').pop().slice(-8).toUpperCase();
  if(r.kind==='image'||r.kind==='video'){
   const poster=r.kind==='video'&&ext==='MOV'&&library.ffmpeg;
   const img=node(r.kind==='image'||poster?'img':'video');
   if(img.tagName==='IMG'){img.loading='lazy';img.alt=r.name}else{img.muted=true;img.preload='metadata'}
   img.onerror=()=>img.replaceWith(node('span',ext));
   img.src=poster?'poster/'+r.id:'media/'+r.id+(r.kind==='video'?'#t=0.15':'');frame.append(img)
  }else frame.append(node('span',r.kind==='audio'?'▂▅▃▇▅▂▃▆▂':ext));
  frame.append(node('span',fmt(r.size),'tag'));
  const detail=node('small');
  detail.append(node('em',r.agent+' · '+source(r)),document.createTextNode('　'+r.stage+'　'+new Date(r.modified*1000).toLocaleDateString('zh-CN')));
  card.append(frame,node('b',r.name),detail);
  if(r.duplicate||r.copies>1||r.locked)card.append(node('small',[r.duplicate?'同内容 '+r.copies+' 份':r.copies>1?'出现 '+r.copies+' 次':'',r.locked].filter(Boolean).join('　')));
  const pick=node('button','','pick');pick.setAttribute('role','checkbox');pick.setAttribute('aria-label','选择 '+r.name);
  pick.disabled=!!r.locked;pick.onclick=()=>toggle(r);entry.append(card,pick);grid.append(entry)
 });sync()
}
function stop(){for(const m of $('player').querySelectorAll('video,audio')){m.pause();m.removeAttribute('src');m.load()}$('player').replaceChildren()}
function preview(i,compatible=false){
 const r=results[i];if(!r)return;
 index=i;stop();
 $('title').textContent=r.name;
 $('info').textContent=[r.agent,source(r),r.stage,fmt(r.size),r.locked,r.thread,r.line?'第 '+r.line+' 行':''].filter(Boolean).join('　·　');
 $('path').textContent=r.path;
 $('thread').hidden=!(r.agent==='Codex'&&r.thread&&r.stage!=='归档会话');
 if(!$('thread').hidden)$('thread').href='codex://threads/'+r.thread;
 $('back').disabled=!i;$('forward').disabled=i===results.length-1;
 $('compat').hidden=compatible||!library.ffmpeg||r.kind!=='video'||!r.name.toLowerCase().endsWith('.mov');
 $('choose').hidden=!!r.locked;$('choose').textContent=picked.has(r.id)?'取消选择':'选中';
 $('same').hidden=!r.duplicate;
 if(['image','video','audio'].includes(r.kind)){
  const media=node(r.kind==='image'?'img':r.kind);
  media.controls=true;media.preload='metadata';
  const progress=node('p',compatible?'正在本机生成兼容预览…':'载入中…');
  media.onerror=()=>{if(media.isConnected)$('player').textContent='无法直接预览。可尝试兼容预览或复制路径查看原文件。'};
  media.onload=media.onloadedmetadata=()=>progress.remove();
  $('player').append(progress,media);media.src=(compatible?'compatible/':'media/')+r.id
 }else $('player').textContent='请用本机应用查看此类型的文件。';
 if(!$('preview').open)$('preview').showModal()
}
function reset(next=null){
 scope=next;
 for(const id of filters)if(id==='query')$(id).value='';else $(id).selectedIndex=0;
 message('');filter()
}
$('preview').onclose=stop;$('close').onclick=()=>$('preview').close();
$('back').onclick=()=>preview(index-1);$('forward').onclick=()=>preview(index+1);
$('compat').onclick=()=>preview(index,true);
$('choose').onclick=()=>{toggle(results[index]);$('preview').close()};
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(results[index].path);$('info').textContent='已复制文件路径'}catch{$('info').textContent='请选中下方路径复制'}};
$('group').onclick=()=>{const r=results[index];$('preview').close();reset(x=>x.agent===r.agent&&x.source===r.source&&x.group===r.group);message('同一分组 · '+r.group+'　点击重置返回全部')};
$('same').onclick=()=>{const h=results[index].duplicate;$('preview').close();reset(x=>x.duplicate===h);message('SHA-256 相同的文件　点击重置返回全部')};
$('multi').onclick=()=>{multi=!multi;if(!multi)picked.clear();sync()};
$('pick').onclick=()=>{const a=pageRows().filter(r=>!r.locked),on=a.some(r=>!picked.has(r.id));for(const r of a)if(on)picked.set(r.id,r);else picked.delete(r.id);sync()};
$('clear').onclick=()=>{picked.clear();sync()};
$('export').onclick=()=>{
 const a=node('a');a.href=URL.createObjectURL(new Blob([JSON.stringify([...picked.values()],null,2)],{type:'application/json'}));
 a.download='agent-media-selection.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
 message('清单包含本机路径，请妥善保管。原文件未移动。')
};
$('review').onclick=async()=>{
 try{
  const d=await api('review',{ids:[...picked.keys()]});
  ticket=d.ticket;$('targets').replaceChildren(...d.items.map(r=>node('p',r.path+'　'+fmt(r.size))));
  $('amount').textContent=d.items.length+' 个文件 · '+fmt(d.items.reduce((n,r)=>n+r.size,0));
  $('confirm').showModal();$('cancel').focus()
 }catch(e){message(e.message)}
};
$('cancel').onclick=()=>$('confirm').close();
$('trash').onclick=async()=>{
 $('trash').disabled=true;$('cancel').disabled=true;
 try{
  const d=await api('trash',{ticket});$('confirm').close();
  for(const id of d.moved)picked.delete(id);
  multi=!!picked.size;await load();
  message('已移入废纸篓 '+d.moved.length+' 项。'+Object.entries(d.skipped).map(([id,why])=>(picked.get(id)?.name||id)+' · '+why).join('，'))
 }catch(e){$('confirm').close();message(e.message)}finally{$('trash').disabled=false;$('cancel').disabled=false}
};
$('confirm').oncancel=e=>{if($('trash').disabled)e.preventDefault()};
for(const id of filters)$(id).oninput=()=>filter();
$('refresh').onclick=()=>load(true);$('reset').onclick=()=>reset();
$('next').onclick=()=>{page++;render()};$('prev').onclick=()=>{page--;render()};
window.addEventListener('focus',()=>{if(library&&!document.querySelector('dialog[open]'))load()});
load();
