'use strict';
const currentSession = () => new URLSearchParams(location.hash.slice(1)).get('session');
let sessionKey = currentSession();
const box = $('bindings');
addEventListener('hashchange',()=>{
  sessionKey=currentSession();
  if(box.open)box.close();
  if(model)paintFollow();
});
let editingBinding = null;
function actionButton(title, fn, cls='') {
  const el=node('button',cls,title);
  el.type='button';
  el.onclick=async()=>{
    el.disabled=true;
    try { await fn(el); }
    catch(e){ if(box.open)$('bindError').textContent=e.message;else toast(e.message); }
    finally {el.disabled=false;}
  };
  return el;
}
const sessionName = id => {
  const p=model.peers[id];
  return p.label+(model.demo?'':' · '+p.suffix)+(sessionKey===id?'（当前）':'');
};
async function mutate(op, link, extra={}) {
  const data={id:active,binding:link?.id,event:link?.event?.id,last:model.thread?.messages.at(-1)?.id,...extra};
  await api(op,data);
  revision=-1;await sync();
}
function bindPanel(editing=null) {
  editingBinding=editing;
  $('chatName').textContent=current().name;
  $('bindError').textContent='';
  const links=model.links||[];
  $('boundItems').replaceChildren();
  for(const b of links) {
    const item=node('div','boundItem'), line=node('div','split'), tools=node('div','inline');
    line.append(node('strong','',sessionName(b.peer)),node('small','',b.paused?'已暂停':'已绑定'));
    item.append(line,node('p','',b.focus||'跟进全部新消息'));
    tools.append(actionButton('修改重点',()=>bindPanel(b)),actionButton(b.paused?'恢复':'暂停',async()=>{
      await mutate(b.paused?'resume':'pause',b);bindPanel();
    }),actionButton('解绑',async el=>{
      if(el.textContent==='解绑'){el.textContent='确认解绑';return;}
      await mutate('unlink',b); bindPanel();
    },'danger'));
    item.append(tools);
    $('boundItems').append(item);
  }
  const options=Object.keys(model.peers).filter(id=>editing?editing.peer===id:!links.some(b=>b.peer===id));
  const select=$('peer');
  select.replaceChildren(...options.map(id=>new Option(sessionName(id),id,false,id===sessionKey)));
  select.disabled=!!editing;
  $('purpose').value=editing?.focus||'';
  $('bindForm').hidden=!options.length;
  $('saveBind').textContent=editing?'保存重点':'确认绑定';
  $('consent').textContent=model.demo?'仅使用虚构来信与示例建议，不调用真实会话。':
    '新来信及引用会进入所选 Codex 会话并交给其模型，可能产生费用。只生成建议，不发送微信。';
  $('bindNote').textContent=model.demo?'可以把同一聊天绑定到两个演示会话。':
    '要添加其他 Session，请在目标会话中说「启动 WDB 侧栏」。暂停会清除待处理建议，恢复后只看新来信。';
  if(!box.open)box.showModal();
  if(editing)$('purpose').focus();
}
$('closeBind').onclick=()=>box.close();
$('connect').onclick=()=>bindPanel();
$('bindForm').onsubmit=async e=>{
  e.preventDefault();
  $('saveBind').disabled=true;
  try {
    await mutate(editingBinding?'focus':'bind',editingBinding,{peer:$('peer').value,focus:$('purpose').value});
    box.close();toast(editingBinding?'已更新关注重点':'已绑定，等候新来信');
  }catch(e){$('bindError').textContent=e.message;}
  finally{$('saveBind').disabled=false;}
};
$('mock').onclick=async()=>{
  try {await api('simulate',{id:active});toast('已写入模拟来信');}catch(e){toast(e.message);}
};
function paintFollow() {
  const c=current(), t=model.thread, links=model.links||[];
  $('bindingBar').hidden=!c||!!c.special||t?.id!==active;
  $('mock').hidden=!model.demo||!links.some(b=>!b.paused);
  $('connect').textContent=links.length?'已绑定 '+links.length+' 个会话':'绑定 Session';
  $('connect').disabled=!links.length&&(!t?.messages.length||t.busy);
  const n=links.filter(b=>!b.paused).length;
  $('watchState').textContent=model.engineError||model.watchError||(model.watching?'正在核对来信':
    n?links.some(b=>model.peers[b.peer].held)?'会话忙，已排队':'监听中':links.length?'已暂停':'');
  const cards=$('suggestions');
  const parts=[];
  for(const b of links){
    const ev=b.event;
    if(!ev&&!b.later)continue;
    const card=node('section','advice'), top=node('div','split');
    top.append(node('strong','',sessionName(b.peer)),node('small','',b.later?'稍后提醒':clock(ev.created)));
    card.append(top);
    if(b.later){parts.push(card);continue;}
    const actions=node('div','inline');
    if(ev.state==='ready'){
      if(ev.reply){
        card.append(node('small','','回复建议'),node('p','',ev.reply));
        actions.append(actionButton('采用回复',async()=>{
          if(draft.value||writing||conflicts.has(active))return toast('请先保留现有草稿，或手动复制建议');
          await mutate('adopt',b,{rev:revs.get(active)}); toast('已放入草稿，未发送');
        },'primary'),actionButton('复制',()=>copy(ev.reply)));
      }
      if(ev.work){
        card.append(node('small','','下一步'),node('p','',ev.work));
        actions.append(actionButton('继续工作',()=>mutate('continue',b)));
      }
      actions.append(actionButton('稍后提醒',()=>mutate('later',b)));
    }else if(ev.state==='done'){
      card.append(node('p','',ev.outcome));
    }else if(ev.state==='failed'||ev.state==='uncertain'){
      card.append(node('p','',ev.error||'结果尚未确认，请先核对原会话。'));
      actions.append(actionButton('重试',()=>mutate('retry',b)));
    }else{
      card.append(node('p','',model.peers[b.peer].held?'等待原会话结束当前工作':ev.state==='continue'?'正在原会话继续工作…':'正在生成建议…'));
    }
    actions.append(actionButton('忽略',()=>mutate('ignore',b)));
    card.append(actions);parts.push(card);
  }
  cards.replaceChildren(...parts);
  cards.hidden=!parts.length;
  if(model.missing?.length&&!model.error){
    const notice=$('inboxNotice');notice.hidden=false;
    for(const link of model.missing)notice.append(actionButton('解除不可见聊天与 '+sessionName(link.peer)+' 的绑定',async el=>{
      if(el.textContent!=='确认解绑'){el.textContent='确认解绑';return;}
      await mutate('unlink',link,{id:link.chat});
    }));
  }
}
// Fetch streaming allows the request to keep the page's same-origin nonce.
async function changes(){
  try {
    const res=await fetch('/changes',{method:'POST',cache:'no-store',credentials:'omit',
      headers:{'Content-Type':'application/json','X-WDB-Page':nonce},body:'{}'});
    if(!res.ok)throw Error();
    const reader=res.body.getReader();
    for(;;){
      const chunk=await reader.read();
      if(chunk.done)break;
      if(!document.hidden&&!writing)await sync();
    }
  }catch{}
  $('sync').textContent='连接中断';
  notice($('inboxNotice'),'侧栏连接已断开',()=>location.reload());
}
sync().then(changes);
