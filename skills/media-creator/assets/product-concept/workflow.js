'use strict';
// Local project model. A reference can feed many shots, a take is one selected input.
const $ = id => document.getElementById(id);
const original = '<!doctype html>\n' + document.documentElement.outerHTML;
let model = JSON.parse($('plan').textContent);
const assets = () => model.assets;
const scene = i => model.shots[i];
const active = () => model.order.filter(i => scene(i).enabled);
const historyStack = [];
let current = 0, pending = null, zoom = 1, panX = 0, panY = 0;
let playing = false, elapsed = 0, since = 0, timer = 0;
const sound = {voice:new Audio(), music:new Audio()};
const names = {voice:'讲述',music:'配乐'};
const num = n => String(n+1).padStart(2,'0');
const showTime = t => Math.max(0,t).toFixed(1)+'s';
const sum = list => list.reduce((a,i) => a + scene(i).duration,0);
const before = () => sum(active().slice(0,active().indexOf(current)));
const sourceTitle = a => a.type==='image'?'图片':'视频';
const notice = (text='拖动留白平移，滚轮缩放。点素材「接入」，再选镜头。') => {
  $('hint').textContent=text;
  $('hint').classList.toggle('busy',pending!==null);
};
function el(tag, parent, text, cls='') {
  const e=document.createElement(tag);
  if(text!=null)e.textContent=text;
  e.className=cls;
  if(parent)parent.append(e);
  return e;
}
function button(parent,text,fn,cls='',title='') {
  const b=el('button',parent,text,cls);
  b.title=title || text;
  b.onclick=e=>{e.stopPropagation();fn()};
  return b;
}
function checkpoint() {
  // Copy the small, mutable part. The embedded media data are immutable strings.
  const {assets:media,...rest}=model;
  historyStack.push({...JSON.parse(JSON.stringify(rest)),assets:media.map(a=>({...a}))});
  if(historyStack.length>24)historyStack.shift();
  $('undo').disabled=false;
}
function prepare(id,thumb=false){
  const a=assets()[id];
  if(!a)return el('div',null,'＋','tile');
  const m=el(a.type==='video'?'video':'img');
  if(a.type==='video'){m.muted=true;m.playsInline=true;m.preload='auto'}
  m.src=a.url;
  m.title=a.name;
  if(!thumb)m.onerror=()=>{$('missing').textContent='无法解码，请换用 JPG、PNG 或 H.264 MP4'};
  return m;
}
function stop(){
  playing=false;
  cancelAnimationFrame(timer);
  for(const a of Object.values(sound))a.pause();
  $('media').firstChild?.pause?.();
  $('play').textContent='▶ 连播';
}
function clock(){
  $('seek').max=sum(active());
  $('seek').value=scene(current).enabled?before()+elapsed:0;
  $('time').textContent=showTime(Number($('seek').value))+' / '+showTime(sum(active()));
}
function sync(m,t){
  if(!m||!m.play)return;
  const pos=Number.isFinite(m.duration)?Math.min(t,Math.max(0,m.duration-.05)):t;
  if(Math.abs(m.currentTime-pos)>.06)m.currentTime=pos;
  if(playing)m.play().catch(err=>{
    if(err.name!=='AbortError')notice('此媒体未能播放，请检查格式或浏览器的音频权限。');
  });
}
function mount(){
  const s=scene(current);
  $('current').textContent=num(current)+'  '+s.name;
  $('media').replaceChildren();
  $('missing').textContent=s.use==null?'待补画面 · '+s.visual:'';
  if(s.use!=null){
    const item=prepare(s.use);
    $('media').append(item);
    sync(item,elapsed);
  }
  for(const [k,m] of Object.entries(sound)){
    const track=model.tracks[k];
    m.volume=track.gain;
    const a=assets()[track.id];
    if(a){
      if(m.getAttribute('src')!==a.url)m.src=a.url;
      sync(m,(k==='voice'?s.start:before())+elapsed);
    }else{m.pause();m.removeAttribute('src')}
  }
  clock();wires();
  for(const e of document.querySelectorAll('[data-shot]')){
    e.classList.toggle(e.classList.contains('node')?'selected':'active',Number(e.dataset.shot)===current);
  }
}
function choose(i,t=0){
  stop();current=i;elapsed=t;mount();properties();
}
function tick(){
  if(!playing)return;
  elapsed=(performance.now()-since)/1000;
  if(elapsed>=scene(current).duration){
    const seq=active(), next=seq[seq.indexOf(current)+1];
    if(next===undefined){stop();elapsed=scene(current).duration;clock();return}
    since+=scene(current).duration*1000;
    elapsed=(performance.now()-since)/1000;
    current=next;mount();properties();
  }
  clock();timer=requestAnimationFrame(tick);
}
$('play').onclick=()=>{
  if(playing)return stop();
  if(!scene(current).enabled||elapsed>=scene(current).duration-.02){current=active()[0];elapsed=0}
  playing=true;since=performance.now()-elapsed*1000;
  mount();properties();$('play').textContent='Ⅱ 暂停';tick();
};
$('seek').oninput=e=>{
  let t=Number(e.target.value);
  for(const i of active()){
    if(t<=scene(i).duration){choose(i,t);return}
    t-=scene(i).duration;
  }
};
function refresh(msg){
  stop();pending=null;elapsed=0;draw();mount();properties();notice(msg);
}
function connect(i){
  if(pending==null)return choose(i);
  checkpoint();current=i;const s=scene(i);
  if(!s.refs.includes(pending))s.refs.push(pending);
  s.use=pending;
  refresh('已接入当前镜头，旁白保持原时间段。选「原镜头」可恢复。');
}
function move(i,by){
  const at=model.order.indexOf(i);
  if(at+by<0||at+by>=model.order.length)return;
  checkpoint();model.order.splice(at,1);model.order.splice(at+by,0,i);current=i;
  refresh('镜头与对应旁白一起移动，配乐连续播放。');
}
function editField(parent,label,obj,key,rows=2){
  const lab=el('label',parent,label), box=el('textarea',lab);
  box.rows=rows;box.value=obj[key];
  box.oninput=()=>{obj[key]=box.value};
}
function dialog(title){
  stop();checkpoint();$('sheet').querySelector('h2').textContent=title;
  $('form').replaceChildren();$('sheet').showModal();return $('form');
}
$('close').onclick=()=>$('sheet').close();
$('sheet').onclose=()=>refresh('文案已更新。已有视频、口型和配音需另行重制。');
$('brief').onclick=()=>{
  const form=dialog('创意与验证 · 待收反馈');
  for(const [k,v] of Object.entries({hypothesis:'要验证的问题',audience:'给谁看',action:'希望对方做什么',criterion:'怎么判断',product:'产品与最初的麻烦',person:'讲述者',setting:'场景与取材范围'}))
    editField(form,v,model.info,k,k==='criterion'?4:2);
};
function prompt(i){
  const s=scene(i),b=model.info;
  return [b.product,s.camera?b.person:'',b.setting,s.visual,s.prompt,
    '参考素材　'+s.refs.map(id=>assets()[id].name).join('、'),'台词　'+s.line,
    '时长　'+showTime(s.duration)].filter(Boolean).join('\n');
}
function properties(){
  const panel=$('props'),s=scene(current);
  panel.replaceChildren();el('h3',panel,'镜头用料 · '+showTime(s.duration));
  const select=el('select',panel);select.setAttribute('aria-label','使用的画面');
  for(const id of [...new Set([...s.takes,...s.refs])]){
    const a=assets()[id];
    select.add(new Option((s.takes.includes(id)?'成镜':'素材')+' / '+a.name,id,false,s.use===id));
  }
  if(s.use==null)select.add(new Option('待补画面','',false,true));
  select.onchange=()=>{if(select.value!==''){checkpoint();s.use=+select.value;refresh()}};
  const tools=el('div',panel,null,'tools');
  button(tools,'原镜头',()=>{checkpoint();s.use=s.takes[0]??null;refresh()});
  button(tools,'＋ 画面',()=>upload('ref',null,current));
  button(tools,'编辑提示词',()=>{
    const form=dialog('镜头 '+num(current)+' · '+s.name);
    editField(form,'镜头内容',s,'visual');
    editField(form,'动作、景别与生成要求',s,'prompt',3);
    editField(form,'台词',s,'line');
    const p=el('textarea',el('label',form,'合成提示词 · 可复制到生成工具'));
    p.readOnly=true;p.rows=7;p.value=prompt(current);form.oninput=()=>p.value=prompt(current);
  });
  el('p',panel,s.line||s.visual);
  const refs=el('div',panel,null,'tools');
  for(const id of s.refs){
    const b=button(refs,'× '+assets()[id].name,()=>{
      checkpoint();s.refs=s.refs.filter(n=>n!==id);
      if(s.use===id)s.use=s.takes[0]??null;
      refresh('已断开这条参考连接，其他镜头不受影响。');
    },'','断开参考连接');
    b.style.cssText='max-width:100%;overflow:hidden;text-overflow:ellipsis';
  }
  el('small',panel,'选素材可替换画面。点 × 断开引用。画面静音，旁白和配乐独立。');
}
function upload(role,replace=null,target=null){
  const file=$('file'),audio=role in names;
  file.value='';file.accept=audio?'audio/mpeg,audio/mp4,audio/wav,audio/ogg':'image/png,image/jpeg,image/webp,image/avif,video/mp4,video/webm,video/quicktime';
  file.onchange=()=>{
    const f=file.files[0];if(!f)return;
    if(!file.accept.split(',').includes(f.type)||!f.size)return notice('文件为空或类型不支持。');
    const reader=new FileReader();
    reader.onload=()=>{
      checkpoint();
      const a={name:f.name,role,type:f.type.split('/')[0],url:reader.result};
      const id=replace??assets().length;assets()[id]=a;
      if(audio)model.tracks[role].id=id;
      if(target!=null){const s=scene(target);s.refs.push(id);s.use=id;current=target}
      refresh('已载入本地文件。所有引用这个素材的镜头都能使用新版。');
      if(!audio&&target==null&&replace==null)fit();
    };
    reader.onerror=()=>notice('读取文件失败。');reader.readAsDataURL(f);
  };
  file.click();
}

function node(key,x,y,title,type,kind){
  const n=el('article',$('nodes'),null,'node '+kind);
  n.id='n'+key;
  const pos=model.positions[key]||{x,y};
  n.style.left=pos.x+'px';n.style.top=pos.y+'px';
  n.dataset.key=key;
  const h=el('div',n,null,'nodeHead');
  el('i',h,type);el('span',h,title).title=title;
  return n;
}
function port(n,fn,title,cls=''){
  return button(n,'',fn,'pin '+cls,title);
}
function draw(){
  $('title').textContent=model.info.title;
  document.title=model.info.title+' · Video Studio';
  $('count').textContent=assets().length+' 份素材  /  '+active().length+' 镜';
  $('nodes').replaceChildren();
  let row=0;
  assets().forEach((a,id)=>{
    if(a.role!=='ref')return;
    const n=node('a'+id,0,row++*125,a.name,sourceTitle(a),'source');
    const body=el('div',n,null,'row');
    body.append(prepare(id,true));
    const menu=el('div',body);
    const link=()=>{
      pending=pending===id?null:id;
      notice(pending===null?undefined:'选一个镜头接入「'+a.name+'」 · Esc 取消');
      draw();
    };
    const count=model.shots.filter(s=>s.refs.includes(id)).length;
    button(menu,'接入 · '+count+' 镜',link,pending===id?'active':'');
    button(menu,'更换素材',()=>upload('ref',id));
    port(n,link,'连接 '+a.name);n.onclick=link;
  });
  if(!row){
    const n=node('empty',0,0,'角色 / 产品 / 场景','素材','source');
    button(n,'＋ 添加参考图或视频',()=>upload('ref'));
  }
  model.shots.forEach((s,i)=>{
    const n=node('s'+i,335,i*146,s.name,num(i),'shot');
    n.dataset.shot=i;
    if(i===current)n.classList.add('selected');
    const h=n.firstChild;
    el('small',h,showTime(s.duration));
    const r=el('div',n,null,'row');
    r.append(prepare(s.use,true));
    const copy=el('div',r);el('p',copy,s.line||s.visual);
    el('small',copy,(s.camera?'出镜 · ':'')+(s.enabled?'':'停用 · ')+(s.use===null?'待补画面':s.use===s.takes[0]?'已选成镜':'已用素材'));
    const connectHere=()=>connect(i);
    port(n,connectHere,'接入镜头 '+num(i),'input');port(n,()=>{},'输出','end').tabIndex=-1;
    n.onclick=connectHere;
  });
  const x=746, top=Math.max(0,model.shots.length*73-310);
  const out=node('out',x,top,'剪辑顺序','合成','trackbox');
  el('small',out.firstChild,showTime(sum(active())));
  for(const i of model.order){
    const s=scene(i);
    const r=el('div',out,null,'track');r.id='r'+i;r.dataset.shot=i;
    if(i===current)r.classList.add('active');
    const e=el('input',r);e.type='checkbox';e.checked=s.enabled;e.title='启用镜头 '+num(i);
    e.onchange=()=>{
      if(active().length===1&&s.enabled){e.checked=true;return notice('时间线至少保留一镜。')}
      checkpoint();s.enabled=e.checked;
      if(!scene(current).enabled)current=active()[0];refresh();
    };
    button(r,num(i),()=>choose(i),'idx');
    el('span',r,s.name).onclick=()=>choose(i);
    button(r,'↑',()=>move(i,-1),'','上移 '+num(i)).disabled=i===model.order[0];
    button(r,'↓',()=>move(i,1),'','下移 '+num(i)).disabled=i===model.order[model.order.length-1];
  }
  button(out,'▶ 从头预览',()=>{choose(active()[0]);$('play').click()},'go');
  for(const [i,k] of ['voice','music'].entries()){
    const track=model.tracks[k];
    const n=node(k,x,top+out.offsetHeight+26+i*111,assets()[track.id]?.name||'待添加',names[k],'trackbox');
    const r=el('div',n,null,'track');
    const slider=el('input',r);slider.type='range';slider.min=0;slider.max=100;slider.value=track.gain*100;
    slider.setAttribute('aria-label',names[k]+'音量');
    const value=el('small',r,slider.value+'%');
    slider.onpointerdown=checkpoint;
    slider.oninput=()=>{track.gain=Number(slider.value)/100;sound[k].volume=track.gain;value.textContent=slider.value+'%'};
    button(r,'静音',()=>{checkpoint();slider.value=track.gain?0:100;slider.oninput()});
    button(r,'更换',()=>upload(k,track.id));
  }
  wires();
}
function wires(){
  const svg=$('lines');svg.replaceChildren();
  function wire(from,to,color,y1,y2,highlight,audio=false){
    if(!from||!to)return;
    const x1=from.offsetLeft+from.offsetWidth,x2=to.offsetLeft+(audio?to.offsetWidth:0);
    const d=Math.max(38,Math.abs(x2-x1)*.48,audio?70:0);
    const line=document.createElementNS(svg.namespaceURI,'path');
    line.setAttribute('d','M'+x1+' '+y1+' C'+(x1+d)+' '+y1+' '+(x2+(audio?d:-d))+' '+y2+' '+x2+' '+y2);
    line.setAttribute('stroke',color);line.setAttribute('fill','none');
    line.setAttribute('stroke-width',highlight?'3':'1.7');line.setAttribute('opacity',highlight?'1':'.42');
    svg.append(line);
  }
  const out=$('nout'),middle=n=>n.offsetTop+n.offsetHeight/2;
  model.shots.forEach((s,i)=>{
    const n=$('ns'+i),r=$('r'+i);
    for(const id of s.refs){
      const a=$('na'+id);
      if(a)wire(a,n,'#8ce4d1',middle(a),middle(n),i===current||pending===id);
    }
    if(s.enabled)wire(n,out,'#ffad75',middle(n),out.offsetTop+middle(r),i===current);
  });
  for(const [i,k] of ['voice','music'].entries()){
    const a=$('n'+k);
    if(model.tracks[k].id!=null)wire(a,out,'#b8affc',middle(a),out.offsetTop+out.offsetHeight-23-i*30,true,true);
  }
}
function view(){
  $('world').style.transform='translate('+panX+'px,'+panY+'px) scale('+zoom+')';
  $('fit').textContent=Math.round(zoom*100)+'% · 全览';
}
function fit(){
  const boxes=[...$('nodes').children];
  const left=Math.min(...boxes.map(n=>n.offsetLeft)),top=Math.min(...boxes.map(n=>n.offsetTop));
  const w=Math.max(...boxes.map(n=>n.offsetLeft+n.offsetWidth))-left+52;
  const h=Math.max(...boxes.map(n=>n.offsetTop+n.offsetHeight))-top;
  const box=$('space');
  zoom=Math.min(1.25,(box.clientWidth-54)/w,(box.clientHeight-130)/h);
  zoom=Math.max(.06,zoom);panX=(box.clientWidth-w*zoom)/2-left*zoom;
  panY=(box.clientHeight-h*zoom)/2-top*zoom;view();
}
function scale(factor,x=$('space').clientWidth/2,y=$('space').clientHeight/2){
  const z=Math.min(2.25,Math.max(.06,zoom*factor));
  panX=x-(x-panX)*z/zoom;panY=y-(y-panY)*z/zoom;zoom=z;view();
}
$('space').onwheel=e=>{
  e.preventDefault();const r=$('space').getBoundingClientRect();
  scale(Math.exp(-e.deltaY*.002),e.clientX-r.left,e.clientY-r.top);
};
let drag=null, moved=false;
$('space').onpointerdown=e=>{
  moved=false;
  if(e.target.closest('button,input,select,#toolbar,#hint'))return;
  const n=e.target.closest('.node');
  drag={n,x:e.clientX,y:e.clientY,left:n?n.offsetLeft:panX,top:n?n.offsetTop:panY};
  e.preventDefault();
};
window.onpointermove=e=>{
  if(!drag)return;
  const {n,x,y,left,top}=drag,dx=e.clientX-x,dy=e.clientY-y;
  if(!moved&&Math.hypot(dx,dy)<4)return;
  if(!moved&&n)checkpoint();moved=true;
  if(n){
    const pos={x:left+dx/zoom,y:top+dy/zoom};
    model.positions[n.dataset.key]=pos;
    n.style.left=pos.x+'px';n.style.top=pos.y+'px';wires();
  }else{panX=left+dx;panY=top+dy;view()}
};
window.onpointerup=window.onpointercancel=()=>drag=null;
$('space').addEventListener('click',e=>{if(moved){moved=false;e.stopPropagation()}},true);
$('less').onclick=()=>scale(.8);$('more').onclick=()=>scale(1.25);
$('fit').onclick=fit;window.onresize=fit;
$('layout').onclick=()=>{checkpoint();model.positions={};draw();fit()};
$('undo').onclick=()=>{
  if(!historyStack.length)return;
  model=historyStack.pop();$('undo').disabled=!historyStack.length;
  refresh('已撤销上一步。');
};
$('undo').disabled=true;
$('add').onclick=()=>upload('ref');
document.onkeydown=e=>{
  if(e.key==='Escape'&&pending!==null){pending=null;notice();draw()}
};
function download(name,content,type){
  const a=el('a');a.download=name;
  a.href=URL.createObjectURL(new Blob([content],{type}));a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function serialize(){
  const data=JSON.stringify(model).replace(/</g,'\\u003c');
  return original.replace(/(<script type="application\/json" id="plan">)[\s\S]*?(<\/script>)/,(_,a,b)=>a+data+b);
}
$('save').onclick=()=>{
  download(model.info.title+'-工作流.html',serialize(),'text/html;charset=utf-8');
  notice('保存为含素材的本地 HTML，重新打开可继续编辑。');
};
current=active()[0];refresh();fit();
