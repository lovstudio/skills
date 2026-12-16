/** Seko's editor can also import local clips when the canvas has no "添加至编辑器". */
import {createHash} from 'node:crypto';
import {readFile,writeFile} from 'node:fs/promises';
const ensure=(ok,msg)=>{if(!ok)throw Error(msg)};
const digest=data=>createHash('sha256').update(data).digest('hex');

export async function timeline(page,canvasId) {
  const url=new URL(await page.url());
  ensure(url.origin==='https://seko.sensetime.com'&&url.pathname==='/creation'&&url.searchParams.get('canvasId')===canvasId&&url.searchParams.get('tab')==='editor','先打开同一项目的原生编辑器');
  await page.waitForFunction(()=>[...document.querySelectorAll('.shot-item-move-cls')].some(n=>n.offsetWidth),undefined,{timeout:12000});
  const state=await page.evaluate(()=>{
    const tiles=[...document.querySelectorAll('.shot-item-move-cls')].filter(n=>n.offsetWidth);
    const lines=document.body.innerText.split('\n');
    const label=lines.find(t=>/^分镜\d+$/.test(t));
    return {blank:lines.some(t=>t.includes('从本地上传素材')),selected:label||null,
      duration:lines.find(t=>/^\/\d+:\d+$/.test(t))?.slice(1),
      blocked:!!document.querySelector('[role=dialog],dialog[open]')||lines.some(x=>/素材上传中|上传失败|订阅 Seko|验证码/.test(x)),
      clips:tiles.map(n=>{
        const thumb=[...n.querySelectorAll('[style]')].find(el=>el.style.backgroundImage)?.style.backgroundImage||'';
        return {duration:n.textContent.match(/(\d{2}:\d{2})$/)?.[1],media:thumb.split('?')[0].replace(/^.*?\/\/[^/]+/,'')};
      })};
  });
  for(const clip of state.clips)clip.media=clip.media?digest(clip.media):null;
  return state;
}

async function newShot(page) {
  const pos=async hover=>page.evaluate(hover=>{
    const n=[...document.querySelectorAll('.shot-item-move-cls')].filter(n=>n.offsetWidth).pop();
    const plus=n.parentElement.querySelector('button:has(.lucide-plus)');
    if(!plus)return null;
    if(hover)n.scrollIntoView({block:'nearest',inline:'center'});
    const b=(hover?n:plus).getBoundingClientRect();
    const x=hover?b.right-6:b.left+b.width/2,y=b.top+b.height/2;
    if(!hover&&(!b.width||!plus.contains(document.elementFromPoint(x,y))))return null;
    return [x,y];
  },hover);
  const enter=await pos(true);ensure(enter,'需要核对时间线末尾的新增分镜按钮');
  await page.mouse.move(...enter);
  await page.waitForFunction(()=>[...document.querySelectorAll('.shot-item-move-cls')].filter(n=>n.offsetWidth).pop()?.parentElement.querySelector('button:has(.lucide-plus)')?.offsetWidth,undefined,{timeout:3000});
  const pt=await pos(false);ensure(pt,'末尾按钮被遮挡');await page.mouse.click(...pt);
}

export async function importPicks(page,plan,path,readOnly=false) {
  const id=plan.p.canvasId;
  ensure(plan.shots.every(s=>s.pick),'逐镜选好一个真实片段');
  const picked=plan.shots.map(s=>plan.files.get(s.pick));
  const file=path+'.seko-editor.json';
  const signatures=[];
  for(const clip of picked)signatures.push(digest(await readFile(clip)));
  const sha=digest(JSON.stringify([id,signatures]));
  const record=await readFile(file,'utf8').then(JSON.parse,e=>{if(e.code!=='ENOENT')throw e});
  ensure(!record||record.sha===sha,'选片清单变化，保留原时间线并先核对项目');
  const done=record?.done||[];
  if(readOnly)ensure(done.length===picked.length,'缺少完整入选回执，请只读检查时间线，勿重复导入');
  let state=await timeline(page,id);
  const same=()=>!state.blocked&&done.every((v,i)=>v&&state.clips[i]?.media===v);
  ensure(same()&&done.length<=picked.length,'已有片段发生变化，请核实编辑器');
  while(!readOnly&&done.length<picked.length){
    const idx=done.length;
    if(state.clips.length===idx&&idx>0){
      await newShot(page);
      await page.waitForFunction(n=>[...document.querySelectorAll('.shot-item-move-cls')].filter(e=>e.offsetWidth).length===n&&document.body.innerText.includes('从本地上传素材'),idx+1,{timeout:9000});
      state=await timeline(page,id);
    }
    ensure(same()&&state.clips.length===idx+1&&state.selected==='分镜'+(idx+1)&&state.blank&&!state.clips[idx].media,'只向当前时间线末尾的空镜头导入，已有内容请人工核对');
    await page.setInputFiles('input[type=file][accept*="video/mp4"]',[picked[idx]]);
    await page.waitForFunction(()=>{
      const n=[...document.querySelectorAll('.shot-item-move-cls')].filter(e=>e.offsetWidth).pop();
      return n&&[...n.querySelectorAll('[style]')].some(el=>el.style.backgroundImage)&&!/素材上传中|从本地上传素材/.test(document.body.innerText);
    },undefined,{timeout:120000});
    state=await timeline(page,id);
    ensure(same()&&state.clips.length===idx+1&&state.clips[idx].media,'导入后请检查时间线');
    done.push(state.clips[idx].media);
    await writeFile(file,JSON.stringify({sha,done}),{mode:0o600});
  }
  ensure(state.clips.length===done.length&&same(),'编辑器镜头数量或顺序不一致');
  return {canvas:id,verified:done.length,picks:plan.shots.map(s=>s.pick),duration:state.duration};
}
