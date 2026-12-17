'use strict';
const $ = id => document.getElementById(id);
const icons = {
  refresh:'M20 11a8 8 0 1 0-2 6M20 4v7h-7',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6',
  filter:'M3 7h5m4 0h9M3 17h10m4 0h4M8 5v4h4V5zm5 10v4h4v-4z',
  more:'M5 11a1 1 0 1 1 0 2 1 1 0 0 1 0-2m7 0a1 1 0 1 1 0 2 1 1 0 0 1 0-2m7 0a1 1 0 1 1 0 2 1 1 0 0 1 0-2',
  chat:'M6 4h12a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3h-7l-5 3v-3a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3M8 9h8m-8 4h5',
  group:'M15 8a3 3 0 1 1-6 0 3 3 0 0 1 6 0M6 19v-1a6 5 0 0 1 12 0v1M5.5 6a3 3 0 0 0 0 5M18.5 6a3 3 0 0 1 0 5M2 18a5 5 0 0 1 3-4.5M22 18a5 5 0 0 0-3-4.5',
  user:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M5 20a7 6 0 0 1 14 0',
  back:'M15 5l-7 7 7 7', x:'M6 6l12 12M6 18 18 6', up:'M6 15l6-6 6 6', down:'M6 9l6 6 6-6',
  copy:'M10 8h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2ZM16 5V3H5a2 2 0 0 0-2 2v10h2',
  quote:'M10 5l-7 6 7 6v-4c5 0 8 1 11 6 0-8-4-11-11-11Z',
  mute:'M3 3l18 18M9 5a6 6 0 0 1 9 5v3M6 8v5l-2 4h11m-5 3h4',
  tick:'M4 12l5 5L20 6', box:'M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM8 12l3 3 5-6',
  emptyBox:'M6 4h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z',
  pin:'M15 3l6 6-3 1-4 5-1 4-8-8 4-1 5-4 1-3ZM9 15l-6 6',
  all:'M4 5h16M4 12h16M4 19h16',
};
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('width','18'); svg.setAttribute('height','18');
  svg.setAttribute('viewBox','0 0 24 24'); svg.setAttribute('fill','none');
  svg.setAttribute('stroke','currentColor'); svg.setAttribute('stroke-width','1.8');
  svg.setAttribute('stroke-linecap','round'); svg.setAttribute('stroke-linejoin','round');
  svg.setAttribute('aria-hidden','true');
  const path = document.createElementNS(svg.namespaceURI,'path');
  path.setAttribute('d', icons[name]); svg.append(path);
  return svg;
}
document.querySelectorAll('[data-icon]').forEach(button => button.append(icon(button.dataset.icon)));
const node = (tag, cls='', text='') => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  el.textContent = text;
  return el;
};
const nonce = document.querySelector('meta[name=wdb-session]').content;
const narrow = matchMedia('(max-width:759px)');
const draft = $('draft'), pane = $('messages');
let model = {chats:[]}, active = '', tab = 'all', kind = 'all', multi = false;
let revision = -1, historyTag = '', listTag = '', first = true, seq = 0, applied = 0, selected = [];
let queue = Promise.resolve(), writing = 0, pollTimer, toastTimer, loading = false;
const revs = new Map(), local = new Map(), positions = new Map(), conflicts = new Set();
const current = () => model.chats.find(c => c.id === active);
let pinsExpanded;
const pending = c => !c.group && !c.special && c.own === false && !c.handled;
const hasDraft = c => local.has(c.id) ? !!local.get(c.id) : c.hasDraft;
const criteria = {all:()=>true, pending, unread:c=>c.unread>0, drafts:hasDraft};
const pad = value => String(value).padStart(2,'0');
function clock(stamp) {
  if (!stamp) return '';
  const d = new Date(stamp*1000);
  return pad(d.getHours()) + ':' + pad(d.getMinutes());
}
function day(stamp) {
  if (!stamp) return '';
  const d = new Date(stamp*1000), now = new Date();
  if (now.toDateString()===d.toDateString()) return '今天';
  now.setDate(now.getDate()-1);
  if (now.toDateString()===d.toDateString()) return '昨天';
  return (d.getFullYear()===new Date().getFullYear()?'':d.getFullYear()+'/') + (d.getMonth()+1) + '/' + d.getDate();
}
function avatar(name, group=false) {
  const chars = Array.from(name);
  const color = chars.reduce((v,c) => v*5 % 83 + c.codePointAt(0),0)%7;
  const box = node('span','avatar a'+color);
  if (group) box.append(icon('group'));
  else box.textContent = chars[0]?.toUpperCase() || '?';
  box.setAttribute('aria-hidden','true');
  return box;
}
function toast(text) {
  clearTimeout(toastTimer);
  $('toast').textContent = text;
  $('toast').hidden = false;
  toastTimer = setTimeout(()=> $('toast').hidden = true, 2500);
}
async function copy(text, message='已复制') {
  if (!text.trim()) return;
  try {
    await navigator.clipboard.writeText(text);
    toast(message);
  } catch {
    $('copyText').value = text;
    $('manual').showModal();
    $('copyText').focus(); $('copyText').select();
  }
}
$('manual').onclose = () => { $('copyText').value = ''; };
function menu(anchor, options) {
  const box = $('menu');
  const choices = options.map(([title, glyph, onClick, on]) => {
    const entry = node('button', on?'on':'');
    entry.append(icon(glyph), title);
    entry.onclick = () => { box.close(); onClick(); };
    return entry;
  });
  $('choices').replaceChildren(...choices);
  const r = anchor.getBoundingClientRect();
  box.showModal();
  box.style.left = Math.max(6, Math.min(innerWidth-box.offsetWidth-8, r.right-box.offsetWidth))+'px';
  box.style.top = Math.max(6, Math.min(innerHeight-box.offsetHeight-8, r.bottom+4))+'px';
}
$('menu').onclick = e => { if(e.target===$('menu')) $('menu').close(); };
window.addEventListener('resize',()=> $('menu').close());
async function api(action, data={}) {
  const res = await fetch('/api',{method:'POST',cache:'no-store',credentials:'omit',
    headers:{'Content-Type':'application/json','X-WDB-Page':nonce},
    body:JSON.stringify({action,...data})});
  const result = await res.json();
  if (!res.ok) throw Error(result.error || '页面已失效，请重新打开 WDB Page。');
  return result;
}
function notice(element, text, retry) {
  element.hidden = !text;
  element.replaceChildren(node('span','',text));
  if (text && retry) {
    const btn = node('button','','重试');
    btn.onclick = retry; element.append(btn);
  }
}
function empty(text, glyph='chat') {
  const el = node('div','empty');
  el.append(icon(glyph),node('p','',text));
  return el;
}
function chatRow(c) {
    const row = node('button',c.pinned?'chat pinned':'chat');
    row.dataset.key = c.id;
    row.setAttribute('aria-current', String(c.id===active));
    const info = node('span','summary'), firstLine = node('span','line'), second = node('span','line');
    firstLine.append(node('b','',c.name));
    if(c.pinned) {
      const mark=node('span','pin-mark');
      mark.title='已置顶';mark.setAttribute('aria-label','已置顶');mark.setAttribute('role','img');
      mark.append(icon('pin'));firstLine.append(mark);
    }
    if(c.muted && c.group) firstLine.append(icon('mute'));
    if(c.handled) firstLine.append(icon('tick'));
    const at = node('time','',day(c.time)==='今天'?clock(c.time):day(c.time));
    firstLine.append(at);
    if(hasDraft(c)) second.append(node('span','draft-label','草稿'));
    if(c.special==='公众号')second.append(node('span','service-label',c.special));
    second.append(node('span','preview',c.preview || (c.special?'暂无消息':c.group?'群聊':'私聊')));
    if(c.unread) second.append(node('span','count'+(c.muted?' muted':''),c.unread>99?'99+':c.unread));
    else if(pending(c)) {
      const dot = node('span','dot');
      dot.title='待回复'; dot.setAttribute('aria-label','待回复');
      second.append(dot);
    }
    info.append(firstLine,second);
    row.append(avatar(c.name,c.group),info);
    row.onclick = () => openChat(c.id);
    return row;
}
function pinPreference() {return model.demo?'wdb.demo.pinsExpanded':'wdb.pinsExpanded';}
function pinnedSection(pins) {
  const section=node('section','pin-section');
  section.setAttribute('aria-label','置顶聊天');
  const items=node('div','pin-items');
  items.id='pinnedChats';items.hidden=!pinsExpanded;
  if(pinsExpanded)items.append(...pins.map(chatRow));
  const toggle=node('button','pin-toggle');
  toggle.id='pinToggle';
  toggle.setAttribute('aria-expanded',String(pinsExpanded));
  toggle.setAttribute('aria-controls',items.id);
  toggle.classList.toggle('contains-active',!pinsExpanded && pins.some(c=>c.id===active));
  toggle.append(icon('pin'),pinsExpanded?'收起置顶聊天':pins.length+' 个聊天已置顶');
  if(pinsExpanded)toggle.append(node('span','pin-count',String(pins.length)));
  const unread=pins.filter(c=>c.unread>0).length;
  if(!pinsExpanded && unread)toggle.append(node('span','pin-count',unread+' 个未读'));
  toggle.append(icon(pinsExpanded?'up':'down'));
  toggle.onclick=()=>{
    pinsExpanded=!pinsExpanded;
    // This is a local display preference. Never store ids, names or messages.
    try {localStorage.setItem(pinPreference(),String(pinsExpanded));} catch {}
    paintList();$('list').scrollTop=0;
    $('pinToggle')?.focus({preventScroll:true});
  };
  section.append(items,toggle);
  return section;
}
function paintList() {
  const query = $('query').value.trim().toLocaleLowerCase();
  if(pinsExpanded===undefined && model.demo!==undefined) {
    try {pinsExpanded=localStorage.getItem(pinPreference())!=='false';} catch {pinsExpanded=true;}
  }
  const signature=JSON.stringify([tab,kind,query,active,pinsExpanded,model.chats,model.updating,model.checking,model.error,
    [...local].map(([id,text])=>[id,!!text])]);
  if(signature===listTag)return;
  listTag=signature;
  const scoped = model.chats.filter(c => (kind==='all'||(!c.special && c.group===(kind==='group'))) &&
    (!query || (c.name+' '+c.preview).toLocaleLowerCase().includes(query)));
  for(const button of $('tabs').children) {
    const key = button.dataset.tab;
    button.setAttribute('aria-pressed',String(tab===key));
    const count = button.querySelector('span');
    if(count) count.textContent = scoped.filter(criteria[key]).length || '';
  }
  // Search, pending, unread, drafts and explicit type filters never hide matches.
  const visible=scoped.filter(criteria[tab]);
  const pins=tab==='all' && kind==='all' && !query ? visible.filter(c=>c.pinned) : [];
  const rows=pins.length ? [pinnedSection(pins),...visible.filter(c=>!c.pinned).map(chatRow)] : visible.map(chatRow);
  const list = $('list'), top = list.scrollTop;
  const focus = list.contains(document.activeElement) ? document.activeElement : null;
  const anchor = top>0 && [...list.querySelectorAll('.chat')].find(el=>el.getBoundingClientRect().bottom>list.getBoundingClientRect().top);
  const offset = anchor && anchor.getBoundingClientRect().top;
  list.setAttribute('aria-busy',String(model.updating));
  if(!rows.length && model.updating && !model.chats.length) {
    list.replaceChildren(...[1,2,3,4].map(()=>node('div','skeleton'))); return;
  }
  const blank = tab==='pending' && kind==='group'?'待回只显示私聊，请切换会话类型':query?'没有匹配的会话':({all:'没有会话',pending:model.checking?'正在核对最后发言人…':'暂无待回私聊',
    unread:'暂无未读消息',drafts:'还没有回复草稿'})[tab];
  list.replaceChildren(...(rows.length?rows:[empty(model.error?'暂时无法读取会话':blank,query?'search':'chat')]));
  list.scrollTop = top;
  const newRow=el=>el && list.querySelector('[data-key="'+el.dataset.key+'"]');
  const moved=newRow(anchor);
  if(moved)list.scrollTop+=moved.getBoundingClientRect().top-offset;
  if(focus)(newRow(focus)||$('pinToggle'))?.focus({preventScroll:true});
}
$('query').oninput = () => {paintList(); $('list').scrollTop=0;};
$('tabs').onclick = e => {
  const btn = e.target.closest('button');
  if(!btn) return;
  tab=btn.dataset.tab; paintList(); $('list').scrollTop=0;
};
$('filter').onclick = () => menu($('filter'),[['all','全部会话','all'],['private','只看私聊','user'],['group','只看群聊','group']]
  .map(([id,title,glyph])=>[title,glyph,()=>{
    kind=id; $('filter').setAttribute('aria-pressed',String(kind!=='all'));
    $('filter').title=title; paintList(); $('list').scrollTop=0;
  },kind===id]));
function bottom() { pane.scrollTop=pane.scrollHeight; }
function nearEnd() {return pane.scrollHeight-pane.scrollTop-pane.clientHeight<65;}
pane.onscroll=()=> $('bottom').hidden=nearEnd();
$('bottom').onclick=bottom;
function fit() {
  draft.style.height='auto';
  draft.style.height=draft.scrollHeight+'px';
  $('copy').disabled=!draft.value.trim();
}
function chosenRows() {
  return (model.thread?.messages||[]).filter(m=>selected.includes(m.id));
}
function showChoice() {
  const rows = chosenRows();
  $('selection').hidden = !rows.length && !multi;
  $('jump').textContent = rows.length===1 ? rows[0].speaker+' · '+rows[0].text :
    (rows.length ? '已选 '+rows.length+' 条消息' : '点击消息，选择回复上下文');
  $('copySelected').disabled=!rows.length;
  pane.classList.toggle('multi',multi || rows.length>1);
  pane.querySelectorAll('.msg').forEach(el=>{
    const yes = selected.includes(el.dataset.key);
    el.classList.toggle('selected',yes);
    const glyph=yes?'tick':multi||rows.length>1?'emptyBox':'quote';
    if(el.dataset.glyph===glyph)return;
    el.dataset.glyph=glyph;
    el.querySelector('.check').replaceChildren(icon(glyph));
    el.querySelector('.bubble').setAttribute('aria-pressed',String(yes));
  });
}
function choose(ids) {
  if(ids.length>30) return toast('每次最多选择 30 条');
  selected=ids;
  const stick=nearEnd();
  showChoice();
  if(stick) bottom();
  edit({chosen:ids});
}
function toggle(id) {
  if(!active) return;
  choose(selected.includes(id) ? selected.filter(x=>x!==id) : [...selected,id]);
}
$('clear').onclick=()=>{multi=false;choose([]);};
$('jump').onclick=()=>document.querySelector('.msg.selected')?.scrollIntoView({block:'center'});
$('copySelected').onclick=()=>copy(chosenRows().map(m=>{
  const reference=m.quote?'\n> '+m.quote.speaker+'：'+m.quote.text:'';
  return day(m.time)+' '+clock(m.time)+'  '+m.speaker+'：'+m.text+reference;
}).join('\n'),'已复制所选消息');
function renderMessages(t, chat) {
  const tag=JSON.stringify([t.id,t.more,t.messages.map(m=>m.id),chat.unread,t.warning,t.error,t.limit]);
  if(tag===historyTag) {
    const older=pane.querySelector('.older');
    if(older && t.limit<300) {
      older.disabled=t.busy;
      older.textContent=t.busy?'读取中…':'加载更早消息';
    }
    return;
  }
  const fresh=!historyTag;
  const stick=nearEnd();
  const anchor=[...pane.querySelectorAll('.msg')].find(el=>el.getBoundingClientRect().bottom>pane.getBoundingClientRect().top);
  const anchorY=anchor?.getBoundingClientRect().top;
  historyTag=tag;
  if(!t.messages.length) {
    pane.replaceChildren(...(t.busy ? [node('div','skeleton'),node('div','skeleton')] :
      [empty(t.error?'消息读取失败':'还没有可显示的消息')]));
    if(t.busy)historyTag='';
    return;
  }
  const parts=[];
  if(t.more) {
    const more=node('button','older',t.limit>=300?'已显示最近 300 条':t.busy?'读取中…':'加载更早消息');
    more.disabled=t.limit>=300||t.busy;more.onclick=()=>sync('more');
    parts.push(more);
  }
  let previous=0;
  for (const [index,m] of t.messages.entries()) {
    if(day(m.time)!==day(previous)) parts.push(node('div','divider',day(m.time)));
    previous=m.time;
    if(!t.warning && chat.unread && index===t.messages.length-chat.unread)
      parts.push(node('div','divider unread','以下为未读消息'));
    if(m.type==='system') {parts.push(node('div','system',m.text));continue;}
    const line=node('div','msg'+(m.own===true?' mine':''));
    line.dataset.key=m.id;
    const body=node('div','body'), who=node('div','byline');
    if(!m.own && (chat.group||m.own===null)) who.append(node('b','',m.speaker));
    if(m.own===null) who.append(node('span','','方向未知'));
    who.append(node('time','',clock(m.time)));
    const bubble=node('div','bubble');
    bubble.setAttribute('role','button');bubble.tabIndex=0;
    bubble.title='选择这条消息作为回复上下文';
    if(m.quote)bubble.append(node('blockquote','',m.quote.speaker+'：'+m.quote.text));
    bubble.append(document.createTextNode(m.text));
    bubble.onclick=()=>{
      if(!window.getSelection()?.isCollapsed)return;
      toggle(m.id);
    };
    bubble.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();toggle(m.id);}};
    bubble.oncontextmenu=e=>{
      if(!window.getSelection()?.isCollapsed) return;
      e.preventDefault();
      menu(bubble,[[selected.includes(m.id)?'取消选择':'选择消息','quote',()=>toggle(m.id)],
        ['复制消息','copy',()=>copy(m.text)],['多选消息','box',()=>{multi=true;if(!selected.includes(m.id))toggle(m.id);else showChoice();}]]);
    };
    body.append(who,bubble);
    const check=node('button','check');
    check.setAttribute('aria-label','选择消息');check.onclick=()=>toggle(m.id);
    if(!m.own)line.append(avatar(m.speaker));
    line.append(body,check); parts.push(line);
  }
  pane.replaceChildren(...parts);
  const replacement=anchor&&pane.querySelector('[data-key="'+anchor.dataset.key+'"]');
  if(fresh && positions.has(active))pane.scrollTop=positions.get(active);
  else if(replacement && !stick) pane.scrollTop+=replacement.getBoundingClientRect().top-anchorY;
  else bottom();
  if(!$('findBar').hidden) searchMessages();
}
function saved(text, problem=false) {
  $('saved').textContent=text;
  $('saved').classList.toggle('problem',problem);
}
function paint() {
  $('demo').hidden=!model.demo;
  $('sync').textContent=model.error?'读取失败':model.updating?'更新中':model.checking?'核对中':clock(model.updated)+' 更新';
  $('sync').title='共 '+model.chats.length+' 个会话，置顶 '+model.chats.filter(c=>c.pinned).length+' 个。待回仅统计对方最后发言的私聊。';
  $('sync').classList.toggle('error',!!model.error);
  $('refresh').classList.toggle('busy',model.updating);
  $('refresh').disabled=model.updating;
  notice($('inboxNotice'),model.error||model.warning,model.error?()=>sync('refresh'):null);
  paintList();
  const t=model.thread, chat=current();
  if(!t || t.id!==active || !chat)return;
  revs.set(active,t.rev);
  $('title').textContent=chat.name;
  const label=chat.special||(chat.group?'群聊':chat.own===false?'对方最后发言':chat.own===true?'我最后发言':'私聊');
  $('subtitle').textContent=(chat.pinned?'置顶 · ':'')+(t.busy?'正在读取消息…':chat.handled?'已在本页处理':label+(chat.unread?' · '+chat.unread+' 条未读':''));
  $('threadRefresh').disabled=t.busy||model.updating;
  $('threadRefresh').classList.toggle('busy',t.busy||model.updating);
  notice($('threadNotice'),t.error||model.error||t.warning||model.warning,t.error?()=>sync('retry'):null);
  const editing=local.has(active);
  const value=editing?local.get(active):t.draft;
  if(value!==draft.value) draft.value=value;
  $('conflict').hidden=!conflicts.has(active);
  if(conflicts.has(active)) saved('草稿有冲突',true);
  if(!editing) saved(t.draft?'草稿已暂存 · 未发送':'仅本次页面保留');
  draft.disabled=false;fit();
  const atBottom=nearEnd(), changed=t.messages.length && (!historyTag||t.chosen.length!==selected.length);
  selected=t.chosen;
  if(selected.length>1)multi=true;
  renderMessages(t,chat);showChoice();
  if(atBottom && changed && !positions.has(active))bottom();
}
async function sync(action='state') {
  const key=active;
  const requestId=++seq;
  try {
    const data=await api(action,{id:key,revision:action==='state'?revision:-1});
    if(active!==key || requestId<applied || writing || !data.chats || data.revision<revision) return;
    applied=requestId;revision=data.revision;model=data;
    paint();
    if(first && data.chats.length) {
      first=false;
      if(!active && data.focus)openChat(data.focus);
      else if(data.demo && !narrow.matches && !active)openChat(data.chats[0].id);
    }
  } catch(e) {
    if(key!==active || requestId<applied)return;
    $('sync').textContent='连接中断';
    const message=e instanceof TypeError?'本机连接已断开，当前内容可能过期。':e.message;
    notice(active?$('threadNotice'):$('inboxNotice'),message,()=>sync('refresh'));
    revision=-1;
  }
}
async function tick() {
  clearTimeout(pollTimer);
  if(!document.hidden && !writing && !loading) {
    loading=true;
    try {await sync();} finally {loading=false;}
  }
  const waiting=model.updating||model.checking||model.thread?.busy||!model.updated;
  pollTimer=setTimeout(tick,document.hidden?10000:waiting?500:1500);
}
function openChat(id) {
  if(active===id)return;
  if(active && historyTag)positions.set(active,pane.scrollTop);
  clearFind();
  active=id;historyTag='';multi=false;selected=[];
  $('desk').classList.toggle('reading',!!active);
  $('thread').hidden=!active;$('welcome').hidden=!!active;
  $('threadNotice').hidden=true;$('selection').hidden=true;$('conflict').hidden=true;
  $('title').textContent=current()?.name||'';$('subtitle').textContent='正在读取消息…';
  $('bottom').hidden=true;
  draft.value='';draft.disabled=true;fit();saved('仅本次页面保留');
  pane.replaceChildren(node('div','skeleton'),node('div','skeleton'));
  paintList();
  revision=-1;
  queue=queue.then(()=>{if(active===id)return sync('open');});
}
function edit(patch) {
  const id=active;
  if(!id||model.thread?.id!==id)return;
  if(conflicts.has(id) && patch.draft!==undefined)return;
  writing++;
  queue=queue.then(async()=>{
    try {
      // Drop superseded input events without ever coalescing across chats.
      if(patch.draft!==undefined && (conflicts.has(id)||local.get(id)!==patch.draft))return;
      const answer=await api('edit',{id,rev:revs.get(id),...patch});
      revs.set(id,answer.rev);
      if(patch.draft!==undefined && local.get(id)===patch.draft) {
        local.delete(id);
        const chat=model.chats.find(c=>c.id===id);
        if(chat && chat.hasDraft!==!!patch.draft){chat.hasDraft=!!patch.draft;paintList();}
        if(model.thread?.id===id)model.thread.draft=patch.draft;
        if(active===id)saved(patch.draft?'草稿已暂存 · 未发送':'仅本次页面保留');
      }
      if(patch.handled!==undefined)toast(patch.handled?'已在本页处理，微信未读数不变':'已恢复');
    } catch(e) {
      if(patch.draft!==undefined) {
        conflicts.add(id);
        if(active===id)$('conflict').hidden=false;
      }
      if(active===id) saved('修改未保存，请核对',true);
      toast(e.message || '未保存，请重试');
    } finally {
      writing--;
      applied=++seq;
      revision=-1;
      if(!writing && id===active && (patch.draft===undefined||conflicts.has(id)))await sync();
    }
  });
}
draft.oninput=()=>{
  fit();if(!conflicts.has(active))saved('正在暂存…');
  local.set(active,draft.value);
  edit({draft:draft.value});
};
$('keepLocal').onclick=()=>{
  conflicts.delete(active);$('conflict').hidden=true;
  edit({draft:draft.value});
};
$('useSaved').onclick=()=>{
  conflicts.delete(active);local.delete(active);$('conflict').hidden=true;
  paint();
};
$('copy').onclick=()=>copy(draft.value,'回复已复制，请到微信粘贴发送');
draft.onkeydown=e=>{
  if((e.metaKey||e.ctrlKey) && e.key==='Enter' && !e.isComposing) {
    e.preventDefault(); $('copy').click();
  }
};
$('back').onclick=()=>openChat('');
$('refresh').onclick=$('threadRefresh').onclick=()=>sync('refresh');
$('more').onclick=()=>{
  const c=current();
  if(!c||model.thread?.id!==active)return;
  menu($('more'),[
    [multi?'退出多选':'多选消息','box',()=>{multi=!multi;if(!multi)choose([]);else showChoice();}],
    ['复制会话名','copy',()=>copy(c.name)],
    [c.handled?'恢复待办':'标为已处理','tick',()=>edit({handled:!c.handled})],
  ]);
};
let matches=[], matchIndex=0;
function showMatch() {
  pane.querySelectorAll('.match').forEach(el=>el.classList.remove('match'));
  $('found').textContent=$('needle').value?(matches.length?(matchIndex+1)+'/'+matches.length:'0 条'):'';
  $('prev').disabled=$('next').disabled=!matches.length;
  const line=matches[matchIndex];
  if(line) {line.classList.add('match');line.scrollIntoView({block:'center'});}
}
function searchMessages() {
  const q=$('needle').value.trim().toLocaleLowerCase();
  matches=q?[...pane.querySelectorAll('.msg')].filter(el=>el.textContent.toLocaleLowerCase().includes(q)):[];
  matchIndex=Math.max(0,matches.length-1);
  showMatch();
}
function clearFind() {
  $('findBar').hidden=true;$('needle').value='';matches=[];showMatch();
}
$('find').onclick=()=>{
  if(!$('findBar').hidden)return clearFind();
  $('findBar').hidden=false;$('needle').focus();searchMessages();
};
$('needle').oninput=searchMessages;
$('needle').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('prev').click();};
$('prev').onclick=()=>{matchIndex=(matchIndex+matches.length-1)%matches.length;showMatch();};
$('next').onclick=()=>{matchIndex=(matchIndex+1)%matches.length;showMatch();};
$('closeFind').onclick=clearFind;
document.onkeydown=e=>{
  if(e.isComposing || document.querySelector('dialog[open]'))return;
  if(e.key==='Escape') {
    if(!$('findBar').hidden)clearFind();
    else if(multi||selected.length)$('clear').click();
    else if(active && narrow.matches)openChat('');
  }
};
document.addEventListener('visibilitychange',()=>{
  if(!document.hidden) {
    if(active)queue=queue.then(()=>sync('open'));
    tick();
  }
});
window.addEventListener('beforeunload',e=>{
  if(local.size) {e.preventDefault();e.returnValue='';}
});
window.addEventListener('resize',()=>{if(active)fit();});
tick();
