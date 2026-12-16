/** Seko production plan. All browser operations use named controls on the user's native canvas. */
import {readFile, realpath, stat} from 'node:fs/promises';
import {resolve, dirname, sep, basename} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {createReadStream} from 'node:fs';
import {openCanvas} from './seko_nodes.mjs';
import {timeline,importPicks} from './seko_editor.mjs';

const keyOf = n => n.name.trim().split(/\s/)[0];
const code = i => 'C'+String(i+1).padStart(2,'0');
const requireThat = (test,msg) => {if(!test) throw Error(msg)};
const promptFor = shot => shot.prompt+(shot.voice ? '\n旁白　'+shot.voice : '');
const safeText = v => typeof v==='string' && v.trim() && !/(?:file:\/\/|\/(?:Users|home|private|Volumes)\/|[a-z]:\\|wxid_|@chatroom|[?&](?:key|token|sign|signature)=|Bearer\s+\S+|(?:API_KEY|SECRET|PASSWORD)\s*[:=])/i.test(v);
const rows = s => s.pick ? [s.takes.find(t=>t.key===s.pick),...s.takes.filter(t=>t.key!==s.pick)] : s.takes;
const refsName='素材';
const mainName='视频';
const takeName=i=>i===0?'入选':'备选'+i;

export async function loadPlan(path) {
  const root=dirname(await realpath(path));
  const {production:p}=JSON.parse(await readFile(path,'utf8'));
  requireThat(p && Array.isArray(p.materials) && p.materials.length && p.shots?.length && Array.isArray(p.shots),'请先准备主体、场景和分镜');
  requireThat(['9:16','16:9','1:1','4:3','3:4','21:9'].includes(p.ratio) && ['720P','1080P','480P'].includes(p.resolution),'检查画幅和清晰度');
  const files=new Map(), refs=new Set();
  async function add(m,ref){
    requireThat(typeof m.key==='string' && /^[A-Z][A-Z0-9_-]{1,14}$/.test(m.key) && !/^C\d+$/.test(m.key) && !files.has(m.key),'素材和候选编号必须唯一，C 加数字留给分镜');
    requireThat(typeof m.file==='string'&&m.file.startsWith('assets/')&&basename(m.file).startsWith(m.key+' ')&&safeText(basename(m.file)),'文件置于任务的 assets/ 下，名称须以编号和空格开头');
    const full=await realpath(resolve(root,m.file));
    requireThat(full.startsWith(root+sep+'assets'+sep)&&basename(full)===basename(m.file)&&
      (ref?/\.(png|jpe?g|mp4|mov)$/i:/\.(mp4|mov)$/i).test(full),'检查素材目录、类型和实际文件名称');
    const f=await stat(full);
    requireThat(f.isFile()&&f.size>0,'文件为空或不是普通文件');
    files.set(m.key,full);
    if(ref) refs.add(m.key);
  }
  for(const m of p.materials){
    requireThat(safeText(m.kind),'为每份素材写明用途');await add(m,true);
  }
  for(const s of p.shots){
    requireThat(safeText(s.title)&&safeText(s.prompt)&&(s.voice===undefined||safeText(s.voice)),'检查分镜标题、画面提示和台词，移除私密信息');
    requireThat(Array.isArray(s.refs)&&s.refs.length&&s.refs.every(k=>refs.has(k))&&new Set(s.refs).size===s.refs.length,'分镜需引用已确认的素材，不能引用成片、未知或重复编号');
    requireThat(Number.isInteger(s.seconds)&&s.seconds>0,'秒数须为正整数');
    s.takes??=[];
    requireThat(Array.isArray(s.takes),'候选列表格式错误');
    const fingerprints=new Set();
    for(const t of s.takes){
      requireThat(['local','seko','shoot'].includes(t.source),'标记候选来自实拍、试剪或 Seko 生成');
      await add(t,false);
      const hash=createHash('sha256');
      for await(const chunk of createReadStream(files.get(t.key)))hash.update(chunk);
      const fingerprint=hash.digest('hex');
      requireThat(!fingerprints.has(fingerprint),'同一分镜的候选文件完全相同');
      fingerprints.add(fingerprint);
    }
    requireThat(s.pick===undefined||s.takes.some(t=>t.key===s.pick),'入选片段必须属于本镜');
  }
  requireThat(p.shots.every(s=>!!s.pick) || p.shots.every(s=>!s.pick),'选片时每镜选一条，未选完时先不填 pick');
  const count=Math.max(...p.shots.map(s=>s.takes.length));
  const slots=p.slots??Math.max(3,count);
  requireThat(Number.isInteger(slots)&&slots>=count&&slots<=6,'预留行数须覆盖所有候选');
  requireThat(!p.model||safeText(p.model),'检查模型名称');
  const used=new Set(p.shots.flatMap(s=>s.refs));
  requireThat(p.materials.every(m=>used.has(m.key)),'请移除未引用的素材，避免多余上传');
  const pitch=p.ratio==='9:16'||p.ratio==='3:4'?540:p.ratio==='1:1'?670:1030;
  const origin=p.origin??[2500,1400];
  requireThat(Array.isArray(origin)&&origin.length===2&&origin.every(Number.isFinite),'画布起点错误');
  const [x,y]=origin, groupRows=[];
  for(let i=0;i<count;i++){
    const items=p.shots.flatMap((s,j)=>rows(s)[i]?[{key:rows(s)[i].key,x:x+1900+j*pitch,y:y+820*i}]:[]);
    groupRows.push({name:p.shots[0].pick?takeName(i):'候选'+(i+1),items});
  }
  const shots=p.shots.map((s,i)=>({...s,key:code(i),x:x+1900+i*pitch,y:y+820*slots}));
  return {p,files,shots,groupRows,x,y,pitch,path:resolve(path)};
}

export function describe(plan) {
  const {shots,p,groupRows}=plan;
  return {canvas:p.canvasId||null,materials:p.materials.length,model:p.model||'当前可用模型',
    group:mainName,ratio:p.ratio,resolution:p.resolution,candidates:shots.reduce((n,s)=>n+s.takes.length,0),
    shots:shots.map(s=>({key:s.key,title:s.title,refs:s.refs,seconds:s.seconds,candidates:s.takes.map(t=>[t.key,t.source]),selected:s.pick||null})),
    rows:groupRows.map(g=>[g.name,g.items.map(t=>t.key)]),links:shots.reduce((a,s)=>a+s.refs.length,0),
    next:!shots.every(s=>s.takes.length)?'检查分镜，等待生成或添加候选':!shots[0].pick?'逐镜选片':'核对入选行后添加至编辑器'};
}

// Restrict clicks to exact labels in the active generation settings or its popup.
async function setting(page,text,dialog=false){
  if(dialog)await page.waitForFunction(t=>[...document.querySelectorAll('[role=dialog]')].some(e=>e.innerText.split('\n').includes(t)),text,{timeout:3500});
  const find=({text,dialog})=>{
    const root=dialog?document.querySelector('[role=dialog]'):document.querySelector('.react-flow__node-blank.selected');
    let panel=root;
    if(!dialog){
      panel=[...document.querySelectorAll('[role=textbox][aria-placeholder]')].find(n=>!/skill/i.test(n.getAttribute('aria-placeholder')));
      while(panel&&!panel.innerText.includes('视频生成'))panel=panel.parentElement;
    }
    const nodes=[...(panel?.querySelectorAll('div,span,button')||[])].filter(e=>e.offsetWidth&&e.innerText?.trim()===text&&![...e.children].some(c=>c.innerText?.trim()===text));
    if(nodes.length!==1)return null;
    const el=nodes[0];if(dialog)el.scrollIntoView({block:'center'});
    const r=el.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;
    const hit=document.elementFromPoint(x,y);
    if(el.contains(hit) || (hit?.contains(el) && hit.innerText?.trim()===text))return [x,y];
  };
  await page.waitForFunction(find,{text,dialog},{timeout:4000}).catch(()=>{});
  const pt=await page.evaluate(find,{text,dialog});
  requireThat(pt,'需要核对当前设置 '+text);
  await page.mouse.click(...pt);
}
async function readSetting(page) {
  return page.evaluate(()=>{
    let e=[...document.querySelectorAll('[role=textbox][aria-placeholder]')].find(n=>!/skill/i.test(n.getAttribute('aria-placeholder')));
    const value=e?.innerText;
    while(e&&!e.innerText.includes('视频生成'))e=e.parentElement;
    if(!e||!value)return [];
    return e.innerText.split(value).pop().split('\n').map(t=>t.trim()).filter(Boolean);
  });
}
export async function configure(page,plan,shot,edit) {
  let a=await readSetting(page);
  const {ratio,resolution,model}=plan.p;
  if(edit){
    if(!a.includes('全能参考')){
      if(!a.includes('首尾帧'))await setting(page,'视频生成');
      a=await readSetting(page);
      if(a.includes('首尾帧')){await setting(page,'首尾帧');await setting(page,'全能参考',true)}
      a=await readSetting(page);
    }
    requireThat(a.includes('全能参考'),'先检查视频参考模式');
    requireThat(!model||a.includes(model),'模型不匹配，核对账号权限和费用。不要代为订阅或静默换模型');
    if(!a.includes(ratio)||!a.includes(resolution)||!a.includes(shot.seconds+'s')){
      const cur=a.find(t=>/^(480P|720P|1080P|4K)$/.test(t));
      requireThat(cur,'未找到画幅控件');await setting(page,cur);
      if(!a.includes(ratio))await setting(page,ratio,true);
      if(!a.includes(resolution))await setting(page,resolution,true);
      const seconds=Number((await page.evaluate(()=>document.querySelector('[role=dialog]')?.innerText.match(/时长\s*(\d+)s/)?.[1])));
      requireThat(seconds&&Math.abs(seconds-shot.seconds)<=30,'请核对模型支持的时长');
      for(let i=0;i<Math.abs(seconds-shot.seconds);i++)await page.press('[role=dialog] [role=slider]',seconds>shot.seconds?'ArrowLeft':'ArrowRight');
      await page.keyboard.press('Escape');
      await page.waitForFunction(()=>!document.querySelector('[role=dialog]'),undefined,{timeout:2200});
      a=await readSetting(page);
    }
  }
  requireThat(['全能参考',ratio,resolution,shot.seconds+'s',...(model?[model]:[])].every(v=>a.includes(v)),shot.key+' 核对分镜设置 '+a.slice(0,9).join(' '));
  return {key:shot.key,model:a[a.indexOf('全能参考')+1],ratio,resolution,seconds:shot.seconds};
}

function indexGraph(state,geometry){
  const byKey=new Map(), positions=new Map(geometry.map(r=>[r.id,r]));
  for(const n of state.nodes){
    const key=keyOf(n);
    requireThat(key&&!byKey.has(key)&&!n.busy&&positions.has(n.id),'等待上传或检查重复名称、缩放和未命名节点');
    byKey.set(key,{...n,...positions.get(n.id)});
  }
  return byKey;
}
export function layout(plan,nodes=new Map()){
  const columns=[[],[]],heights=[0,0],items=[];
  const firstWidth=Math.max(480,...plan.p.materials.filter(m=>m.kind!=='场景').map(m=>nodes.get(m.key)?.w||0));
  for(const m of plan.p.materials){
    const i=m.kind==='场景'?1:0;
    const x=plan.x+(i?firstWidth+140:0), y=plan.y+heights[i];
    items.push({key:m.key,x,y});
    heights[i]+=Math.max(i?500:660,(nodes.get(m.key)?.h||0)+140);
    columns[i].push(m.key);
  }
  return {items,columns};
}
export async function execute(page,plan,action){
  const {p,shots,files,groupRows}=plan;
  requireThat(typeof p.canvasId==='string'&&/^\d+$/.test(p.canvasId),'操作前先从 Seko 页面确认实际 canvasId');
  if(action==='timeline')return timeline(page,p.canvasId);
  if(action==='import'||action==='verify-editor')return importPicks(page,plan,plan.path,action==='verify-editor');
  requireThat(['build','verify','select','inspect'].includes(action),'未知操作');
  const edit=action==='build';
  const board=await openCanvas(page,p.canvasId);
  const state=async()=>indexGraph(await board.inspect(),await board.geometry());
  if(action==='inspect')return board.inspect();
  await page.cdp('Emulation.setDeviceMetricsOverride',{width:Math.max(7800,Math.min(13800,4200+plan.pitch*shots.length)),height:4800,deviceScaleFactor:0.36,mobile:false});
  await board.fit();
  let g=await state();
  const refLayout=layout(plan);
  const allowed=new Set([...files.keys(),...shots.map(s=>s.key),refsName,mainName,...groupRows.map(r=>r.name)]);
  requireThat([...g.keys()].every(k=>allowed.has(k)),'存在本任务之外的节点，请先核对项目与清单');
  async function place(items) {
    const pending=items.filter(i=>!g.has(i.key));
    for(let i=0;i<pending.length;i+=4){
      await board.upload(pending.slice(i,i+4).map(n=>files.get(n.key)));
      await board.fit();
    }
    g=await state();
    if(items===refLayout.items){
      const updated=layout(plan,g).items;
      requireThat(updated.every(i=>i.x+g.get(i.key).w<shots[0].x-90),'参考图过宽，先为画布制作等比缩略代理');
      items.splice(0,items.length,...updated);
    }
    const pos=new Map(items.map(item=>[item.key,item]));
    const placed=new Set();
    // Topmost cards can cover other cards after Seko inserts several files at once.
    for(let pass=0;pass<items.length && placed.size<items.length;pass++){
      let before=placed.size;
      for(const n of [...g.values()].reverse()){
        const target=pos.get(keyOf(n));
        if(!target||placed.has(target.key))continue;
        try{
          if(Math.max(Math.abs(n.x-target.x),Math.abs(n.y-target.y))>30)
            await board.move(target.key,target.x,target.y);
          placed.add(target.key);
        }catch(e){
          if(!e.message.includes('遮挡'))throw e;
        }
      }
      if(placed.size===before)throw Error('请检查被遮挡的素材');
    }
    await board.fit();g=await state();
  }
  if(edit&&!g.has(refsName))await place(refLayout.items);
  const settings=[];
  for(const shot of shots){
    const title=shot.key+' '+shot.title;
    const prompt=promptFor(shot);
    if(!g.has(shot.key)){
      requireThat(edit&&!g.has(mainName),'缺少分镜 '+shot.key);
      await board.branch(shot.refs[0],shot.x+180,shot.y+320,title,prompt);
      await board.fit();
    }else requireThat(g.get(shot.key).name===title,'分镜名称与清单不一致 '+shot.key);
    if(edit)for(const ref of shot.refs)await board.link(ref,shot.key);
    const read=()=>configure(page,plan,shot,edit);
    settings.push(await board.check(shot.key,prompt,read));
    if(edit&&!g.has(mainName)){
      await board.move(shot.key,shot.x,shot.y);
      await board.fit();
    }
    g=await state();
  }
  if(edit)for(const r of groupRows)if(!g.has(r.name))await place(r.items);
  const groups=[{name:refsName,items:refLayout.items},{name:mainName,items:shots},...groupRows];
  if(edit)for(const r of groups){
    if(g.has(r.name)||r.items.length<2||r.name.startsWith('候选'))continue;
    await board.group(r.items.map(i=>i.key),r.name);
    await board.fit();g=await state();
  }
  const report=audit(plan,await board.inspect(),await board.geometry());
  if(action==='select'){
    requireThat(shots.every(s=>s.pick),'需先逐镜选片');
    await board.deselect();
    const keys=shots.map(s=>s.pick);
    const points=await page.evaluate(keys=>keys.map(k=>{
      const el=[...document.querySelectorAll('.react-flow__node')].find(e=>e.innerText.startsWith(k+' '));
      const r=el.getBoundingClientRect();
      return [r.x+Math.min(r.width*.2,30),r.y+Math.min(r.height*.25,40)];
    }),keys);
    try{
      for(let i=0;i<points.length;i++){
        await page.mouse.move(...points[i]);
        if(i===1)await page.keyboard.down('Meta');
        await page.mouse.click(...points[i]);
      }
    }finally{if(keys.length>1)await page.keyboard.up('Meta')}
    const selected=await page.evaluate(()=>[...document.querySelectorAll('.react-flow__node.selected')].map(n=>n.innerText.split(' ')[0]));
    requireThat(selected.sort().join()===keys.slice().sort().join(),'实际选中内容不符，不得添加');
    report.toolbar=await page.evaluate(()=>[...document.querySelectorAll('button')].filter(n=>n.offsetWidth&&/^(添加[至到]编辑器|合成视频)$/.test(n.innerText)).map(n=>n.innerText));
  }
  return {...report,settings,selected:action==='select'};
}


export function audit(plan,graph,geometry){
  const g=indexGraph(graph,geometry);
  const get=k=>{requireThat(g.has(k),'缺少节点 '+k);return g.get(k)};
  const names=new Map(graph.nodes.map(n=>[n.id,keyOf(n)]));
  const actual=graph.links.map(([u,v])=>names.get(u)+'>'+names.get(v)).sort();
  const expected=plan.shots.flatMap(s=>s.refs.map(k=>k+'>'+s.key)).sort();
  requireThat(JSON.stringify(actual)===JSON.stringify(expected),'素材引用与分镜不一致，请核对源节点和目标');
  const groups=[{name:refsName,items:plan.p.materials},{name:mainName,items:plan.shots},...plan.groupRows];
  const right=Math.max(...plan.p.materials.map(m=>get(m.key).x+get(m.key).w));
  for(const {name,items} of groups){
    if(items.length<2||name.startsWith('候选'))continue;
    const group=get(name);
    requireThat(group.group,'检查分组 '+name);
    const members=[...g.values()].filter(n=>!n.group&&n.x+n.w/2>group.x&&n.y+n.h/2>group.y&&n.x+n.w/2<group.x+group.w&&n.y+n.h/2<group.y+group.h).map(keyOf);
    requireThat(members.sort().join()===items.map(n=>n.key).sort().join(),'分组范围不符 '+name);
  }
  let previous=right;
  for(const s of plan.shots){
    const col=get(s.key);
    requireThat(!col.group&&col.name===s.key+' '+s.title,'分镜与任务不一致 '+s.key);
    requireThat(col.x>previous,'分镜顺序或间距不对 '+s.key);previous=col.x+col.w;
    let bottom=-Infinity;
    for(const t of rows(s)){
      const n=get(t.key);
      requireThat(Math.abs(n.x-col.x)<=60&&n.y>bottom&&n.y+n.h<col.y,'候选不在对应分镜列 '+t.key);
      bottom=n.y+n.h;
    }
  }
  return {canvas:plan.p.canvasId,shots:plan.shots.length,links:actual.length,groups:groups.filter(g=>g.items.length>1&&!g.name.startsWith('候选')).map(g=>g.name),
    candidates:plan.shots.reduce((a,s)=>a+s.takes.length,0),picks:plan.shots.map(s=>s.pick||null)};
}

function main(args) {
  const [path,action='plan',space,label]=args;
  if(!path)throw Error('node scripts/seko_workflow.mjs PLAN.json [plan|build|inspect|verify|select|timeline|import|verify-editor] [SPACE PAGE]');
  if(action==='plan')return loadPlan(path).then(p=>console.log(JSON.stringify(describe(p),null,2)));
  requireThat(/^[1-9]\d*$/.test(space)&&/^p[1-9]\d*$/.test(label),'使用实际 Ego 任务空间与页面编号');
  const runner='const m=await import('+JSON.stringify(import.meta.url)+');\n'+
    'const job=await m.loadPlan('+JSON.stringify(resolve(path))+');\n'+
    'const task=await taskSpace('+Number(space)+');const page=task.page('+JSON.stringify(label)+');\n'+
    'console.log(JSON.stringify(await m.execute(page,job,'+JSON.stringify(action)+')));';
  const r=spawnSync('ego-browser',['nodejs'],{input:runner,encoding:'utf8'});
  if(r.error)throw r.error;
  process.stdout.write(r.stdout);
  process.stderr.write(r.stderr);
  process.exitCode=r.status??1;
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
  try{await main(process.argv.slice(2))}catch(e){console.error(e.message);process.exitCode=1}
}
