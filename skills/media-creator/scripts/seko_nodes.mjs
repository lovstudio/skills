/** Native Seko controls only. No model submission, credits, sharing or deletion. */
export async function openCanvas(page, expectedId) {
  const selector = '.react-flow__node';
  async function guard() {
    const u = new URL(await page.url());
    const linked = u.pathname === '/creation' && u.searchParams.get('tab') === 'canvas' &&
      /^\d+$/.test(u.searchParams.get('id')||'') &&
      (!u.searchParams.has('storyId') || u.searchParams.get('storyId') === u.searchParams.get('id'));
    if (!expectedId || u.origin !== 'https://seko.sensetime.com' ||
        !(u.pathname === '/infinite-canvas' || linked) ||
        u.searchParams.getAll('canvasId').length !== 1 || u.searchParams.get('canvasId') !== expectedId)
      throw Error('先核对 Seko 项目');
    const gated = await page.evaluate(() => !document.querySelector('.react-flow__pane') ||
      [...document.querySelectorAll('dialog[open],[role=dialog]')].some(e=>e.offsetWidth>0));
    if (gated) throw Error('请检查登录、权限或弹窗');
  }
  await guard();
  async function inspect() {
    await guard();
    return page.evaluate(() => {
      const nodes = [...document.querySelectorAll('.react-flow__node')].map(el => ({
        id: el.dataset.id, name: el.querySelector('.card-text-node')?.innerText || '',
        group: el.classList.contains('react-flow__node-group'),
        busy: /上传中|上传失败/.test(el.innerText)
      }));
      const links = [...document.querySelectorAll('.react-flow__edge')].map(el =>
        (el.getAttribute('aria-label') || '').match(/^Edge from (\S+) to (\S+)$/)?.slice(1) || []);
      return {nodes,links};
    });
  }
  async function settle() {
    await page.evaluate(async () => {
      let old='', same=0;
      for(let i=0;i<100 && same<8;i++){
        await new Promise(resolve=>requestAnimationFrame(resolve));
        const v=document.querySelector('.react-flow__viewport')?.style.transform;
        same=v===old?same+1:0;old=v;
      }
    });
  }
  async function deselect() {
    const p=await page.evaluate(()=>{
      const pane=document.querySelector('.react-flow__pane'),r=pane.getBoundingClientRect();
      for(const x of [.92,.55,.27,.16,.82])for(const y of [.08,.45,.7,.91]){
        const a=r.x+x*r.width,b=r.y+y*r.height;
        if(document.elementFromPoint(a,b)===pane)return [a,b];
      }
    });
    if (!p) throw Error('没有可用的画布留白');
    await page.mouse.click(...p);
  }
  async function fit() {
    await guard();await deselect();await page.keyboard.press('Meta+0');await settle();
  }
  async function drag([x,y],[u,v]) {
    await page.mouse.move(x,y);await page.mouse.down();
    try {
      await page.mouse.move(x+5,y+4);
      await page.mouse.move(u,v,{steps:16});
      await page.mouse.move(u+1,v+1);
    } finally {await page.mouse.up()}
  }
  async function locate(key) {
    const state=await inspect();
    const found=state.nodes.filter(n=>n.name.split(/\s/)[0]===key);
    if(found.length!==1||found[0].busy)throw Error('检查节点名称、上传结果与缩放比例 '+key);
    const id=found[0].id;
    const box=await page.evaluate(id=>{
      const el=[...document.querySelectorAll('.react-flow__node')].find(n=>n.dataset.id===id);
      const view=document.querySelector('.react-flow__viewport'),o=view.getBoundingClientRect();
      const scale=new DOMMatrix(getComputedStyle(view).transform).a;
      const r=el.getBoundingClientRect();
      for(const a of [.25,.75,.5,.1,.9])for(const b of [.33,.7,.16]){
        const x=r.x+a*r.width,y=r.y+b*r.height,h=document.elementFromPoint(x,y);
        if(h?.closest('.react-flow__node')===el&&!h.closest('.nodrag,input,button'))
          return {x:r.x,y:r.y,w:r.width,h:r.height,scale,ox:o.x,oy:o.y,hit:[x,y]};
      }
    },id);
    if(!box)throw Error('节点被遮挡或在视区外 '+key);
    return {...box,id};
  }
  async function port(node) {
    await page.mouse.move(node.x+node.w-12,node.y+node.h/2);
    const pt=await page.evaluate(id=>{
      const el=[...document.querySelectorAll('[data-canvas-side=right]')].find(n=>n.dataset.canvasNodeId===id);
      if(!el)return;
      const r=el.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2];
    },node.id);
    if(!pt)throw Error('缺少引用端口');
    return pt;
  }
  async function free(point) {
    if(!await page.evaluate(([x,y])=>document.elementFromPoint(x,y)?.classList.contains('react-flow__pane'),point))
      throw Error('落点已占用，请调整坐标');
  }
  async function rename(id,name) {
    if(!/^[\w-]+$/.test(id))throw Error('节点标识异常');
    const label=selector+'[data-id="'+id+'"] .card-text-node';
    await page.dblclick(label);
    const input=selector+' input[type=text]';
    await page.waitForSelector(input);await page.fill(input,name);await page.press(input,'Enter');
    await page.waitForFunction(([s,t])=>document.querySelector(s)?.innerText===t,[label,name],{timeout:3000});
  }
  async function upload(files) {
    await guard();await deselect();
    if(!files.length||files.some(s=>!/\.(png|jpe?g|mp4|mov|mp3|wav)$/i.test(s)))throw Error('检查媒体格式');
    const before=await inspect();
    const keys=files.map(s=>s.split('/').pop().split(/\s/)[0]);
    if(keys.some(k=>!k||before.nodes.some(n=>n.name.split(/\s/)[0]===k))||new Set(keys).size!==keys.length)
      throw Error('素材前缀已存在，请勿重复上传');
    await page.setInputFiles('input[type=file][accept^=".png,.jpg,.jpeg,.mp4"]',files);
    await page.waitForFunction(keys=>keys.every(k=>[...document.querySelectorAll('.react-flow__node')]
      .some(e=>e.innerText.startsWith(k+' ')&&!/上传中|上传失败/.test(e.innerText))),keys,{timeout:180000});
    return inspect();
  }
  async function move(key,x,y) {
    await deselect();const n=await locate(key);
    const [a,b]=n.hit,dx=n.ox+x*n.scale-n.x,dy=n.oy+y*n.scale-n.y;
    if(Math.max(Math.abs(dx),Math.abs(dy))<14)return;
    const dest=[a+dx,b+dy];
    if(!await page.evaluate(([x,y])=>!!document.elementFromPoint(x,y)?.closest('.react-flow'),dest))
      throw Error('目标在画布外，先调整缩放');
    await drag(n.hit,dest);await deselect();
    const r=await locate(key);
    if(Math.max(Math.abs((r.x-r.ox)/r.scale-x),Math.abs((r.y-r.oy)/r.scale-y))>60)
      throw Error('需回看布局 '+key);
  }
  async function link(from,to) {
    await deselect();
    const a=await locate(from), b=await locate(to);
    const linked=s=>s.links.some(([u,v])=>u===a.id&&v===b.id);
    if(linked(await inspect()))return;
    await drag(await port(a),b.hit);await settle();
    if(!linked(await inspect()))throw Error('未建连线，请检查素材类型与目标节点 '+to);
  }
  async function branch(from,x,y,name,text) {
    const before=await inspect(),key=name.split(/\s/)[0];
    if(!key||!text.trim()||before.nodes.some(e=>e.name.split(/\s/)[0]===key))
      throw Error('检查分镜名称和提示词，勿重复建镜');
    await deselect();const n=await locate(from),dest=[n.ox+x*n.scale,n.oy+y*n.scale];
    await free(dest);await drag(await port(n),dest);await settle();
    const newNodes=(await inspect()).nodes.filter(a=>!before.nodes.some(b=>a.id===b.id));
    if(newNodes.length!==1)throw Error('请核对新增节点');
    const id=newNodes[0].id;
    const editor='[role=textbox][aria-placeholder]:not([aria-placeholder*="Skill"]):not([aria-placeholder*="skill"])';
    if(!await page.evaluate(([s,id])=>{
      const editors=document.querySelectorAll(s),el=editors[0];
      if(editors.length!==1||document.querySelector('.react-flow__node-blank.selected')?.dataset.id!==id)return false;
      const t=el.innerText.replace(/[\ufeff\u200b]/g,'').trim();
      return !t||t===el.getAttribute('aria-placeholder');
    },[editor,id]))throw Error('保护已有提示词，请确认所选镜头');
    await page.click(editor);await page.keyboard.insertText(text);
    if(!await page.evaluate(([s,t])=>document.querySelector(s).innerText.includes(t),[editor,text]))
      throw Error('提示词回读失败');
    await rename(id,name);await deselect();
    if(!(await inspect()).links.some(([u,v])=>u===n.id&&v===id))throw Error('未发现引用关系');
  }
  async function select(keys) {
    await deselect();const items=[];
    for(const key of keys)items.push(await locate(key));
    const start=[Math.min(...items.map(n=>n.x))-24,Math.min(...items.map(n=>n.y))-8];
    const end=[Math.max(...items.map(n=>n.x+n.w))+28,Math.max(...items.map(n=>n.y+n.h))+5];
    await free(start);await drag(start,end);
    const selected=await page.evaluate(()=>[...document.querySelectorAll('.react-flow__node.selected')].map(n=>n.dataset.id));
    if(selected.sort().join()!==items.map(n=>n.id).sort().join())throw Error('框选范围与预期不符');
  }
  async function group(keys,name) {
    await select(keys);
    const before=await inspect();await page.keyboard.press('Meta+g');await settle();
    const groups=(await inspect()).nodes.filter(n=>n.group&&!before.nodes.some(b=>b.id===n.id));
    if(groups.length!==1)throw Error('检查分组状态');
    await rename(groups[0].id,name);await deselect();
  }
  async function check(key,text,read) {
    await deselect();const node=await locate(key);
    await page.mouse.click(...node.hit);
    await page.waitForFunction(t=>[...document.querySelectorAll('[role=textbox]')].some(n=>n.innerText.includes(t)),text,{timeout:3000});
    const value=read?await read():undefined;
    await deselect();
    return value;
  }
  async function geometry() {
    await guard();
    return page.evaluate(()=>{
      const el=document.querySelector('.react-flow__viewport'),o=el.getBoundingClientRect();
      const scale=new DOMMatrix(getComputedStyle(el).transform).a;
      return [...el.querySelectorAll('.react-flow__node')].map(n=>{
        const r=n.getBoundingClientRect(),v=x=>Math.round(x/scale);
        return {id:n.dataset.id,x:v(r.x-o.x),y:v(r.y-o.y),w:v(r.width),h:v(r.height)};
      });
    });
  }
  return {inspect,fit,upload,move,branch,link,group,check,geometry,select,deselect};
}
