// Executed through ego-browser nodejs on stdin by video_library.py.
// Never export page URLs, raw library entries or browser diagnostics.
const crypto = await import('node:crypto');
const fs = await import('node:fs/promises');
const path = await import('node:path');
const ensure = (ok, code) => { if (!ok) throw Object.assign(new Error(code), {stage:code}); };
const hash = data => crypto.createHash('sha256').update(data).digest('hex');
const accountOK = page => page.evaluate(account => {
  const names = [...document.querySelectorAll('.mp_account_box .acount_box-nickname,.weui-desktop-account__nickname')]
    .filter(n => n.getBoundingClientRect().width).map(n => n.innerText.trim().replace(/\s+/g,' '));
  return location.origin === 'https://mp.weixin.qq.com' && names.length > 0 &&
    names.every(name => name === account);
}, cfg.account);

async function enter(lib) {
  const initial = await lib.url();
  ensure(lib.openedBy === 'agent' && /^(chrome:\/\/newtab\/?|about:blank|chrome:\/\/new-tab-page\/?)$/.test(initial),
    'expected_new_tab');
  await lib.goto('https://mp.weixin.qq.com/');
  await lib.waitForFunction(()=>/内容管理|扫码登录/.test(document.body.innerText),undefined,{timeout:15000});
  ensure(await accountOK(lib), 'account_or_login');
  await lib.click('text="内容管理"',{label:'核对公众号素材库入口'});
  await lib.waitForSelector('loc=role:link[name="素材库"]',{state:'visible',timeout:8000});
  await lib.click('loc=role:link[name="素材库"]',{label:'进入已授权的素材库'});
  await lib.waitForFunction(()=>location.pathname==='/cgi-bin/filepage' && document.readyState==='complete' &&
    [...document.querySelectorAll('li.weui-desktop-tab__nav a')].some(x=>
      x.innerText.trim()==='视频' && x.getBoundingClientRect().width>0),undefined,{timeout:20000});
  ensure(await accountOK(lib), 'wrong_library');
  await lib.click('li.weui-desktop-tab__nav a:text-is("视频")',{label:'只读核对视频列表'});
  await lib.waitForSelector('.weui-desktop-simple-video__title',{state:'visible',timeout:15000});
}

async function inspect(lib) {
  ensure(await accountOK(lib), 'wrong_library');
  const rows = await lib.evaluate(()=>{
    if (location.pathname!=='/cgi-bin/appmsg' ||
        document.querySelector('.weui-desktop-tab__nav_current a')?.innerText.trim()!=='视频') return [];
    const labels = [...document.querySelectorAll('.weui-desktop-simple-video__title')];
    let n=labels[0];
    while(n && !n.__vue__) n=n.parentElement;
    const body=n?.__vue__?.$props.data?.body;
    if(!labels.length || body?.length!==labels.length) return [];
    return labels.map((label,i)=>{
      const item=body[i].name.data;
      const status=label.closest('tr')?.cells[1]?.innerText.trim();
      const normalize=text=>text.trim().replace(/\s+/g,' ');
      if(normalize(label.innerText)!==normalize(item.title) || !item.vid || item.vid!==body[i].status.data.vid) return null;
      return {title:item.title, id:item.vid, status};
    });
  });
  ensure(rows.length && rows.every(Boolean), 'library_structure');
  const digest = row => hash(JSON.stringify(row.id));
  const hits = rows.filter(row=>row.title.trim().replace(/\s+/g,' ')===cfg.title);
  if(cfg.mode==='audit' && !hits.length) return 'not_visible';
  ensure(rows.some(row=>cfg.controls.includes(digest(row))), 'account_identity_mismatch');
  if(cfg.mode!=='audit') {
    ensure(!hits.length,'already_listed');
    return;
  }
  ensure(hits.length===1 && digest(hits[0])===cfg.expected,'library_identity_mismatch');
  if(hits[0].status==='已通过') return 'approved';
  return /转码中|审核中/.test(hits[0].status) ? 'pending' : 'unverified';
}

async function openForm(lib) {
  const pop=lib.waitForEvent('popup',{timeout:12000});
  await lib.click('loc=role:button[name="添加"]',{label:'打开空白视频素材表单'});
  const page=await pop;
  await page.waitForLoadState('domcontentloaded');
  await page.waitForFunction(()=>{
    const input=document.querySelector('input[name=vid][type=file]');
    for(let node=input;node;node=node.parentElement) {
      for(let vm=node.__vue__;vm;vm=vm.$parent) {
        if(vm.$options.name==='mp-video-upload' && vm.uploaderObj && input.form)
          return document.body.innerText.includes('添加视频') && !!document.querySelector('input[name=title]');
      }
    }
    return false;
  },undefined,{timeout:20000});
  return page;
}

async function guard(lib,page) {
  await inspect(lib);
  ensure(await page.evaluate(() => {
    const rule=[...document.links].find(a=>a.innerText.includes('公众平台视频上传服务规则'));
    return location.origin==='https://mp.weixin.qq.com' && location.pathname==='/cgi-bin/appmsg' &&
      document.body.innerText.includes('添加视频') && rule && new URL(rule.href).origin===location.origin &&
      new URL(rule.href).searchParams.get('key')==='11534769283aZG4O' &&
      document.querySelectorAll('input[type=file][name=vid]').length===1;
  }), 'unexpected_page_or_rules');
}
const state = page => page.evaluate(() => {
  const input=document.querySelector('input[name=vid][type=file]');
  let v=input, uploader, form;
  while(v && !form) {
    for(let vm=v.__vue__;vm;vm=vm.$parent){
      if(vm.$options.name==='mp-video-upload') uploader=vm;
      if(vm.$options.name==='mp-video-edit-form') form=vm;
    }
    v=v.parentElement;
  }
  if(!form || !uploader) return null;
  const checks=[...document.querySelectorAll('input[type=checkbox]')].filter(x=>x.getBoundingClientRect().width>0);
  const modeOK=checks.length===2 && !checks[0].checked
    && checks[1].closest('label').innerText.includes('公众平台视频上传服务规则');
  const cover=form.$refs.cover;
  return {
    valid:!!(modeOK && form.isAddVideo && uploader.uploaderObj &&
      typeof form.polosave==='function' && typeof form.onClickSave==='function' &&
      typeof cover?.onClickCover==='function' && typeof cover.validate==='function'),
    empty: !form.form.title && !form.form.vid && !input.files.length && form.videoStatus===0,
    title:form.form.title, consent: !!form.form.agree && !!checks[1]?.checked,
    unchecked: !form.form.agree && !checks[1]?.checked,
    status:form.videoStatus, inProgress:!!(form.isSaveBtnLoading||form.isSaveBtnLoading2),
    saveEnabled:form.isSaveBtnDisabled===false && [...document.querySelectorAll('button')].filter(b=>b.innerText.trim()==='保存'&&!b.disabled&&b.getBoundingClientRect().width).length===1,
    recs:cover?.recommendCovers?.length||0,coverCount:[...document.querySelectorAll('.cover__preview img')].filter(e=>e.naturalWidth>0).length
  };
});

async function upload(lib,page) {
  await guard(lib,page);
  const start=await state(page);
  ensure(start?.valid && start.empty && !start.inProgress && start.unchecked, 'form_not_empty');
  if(cfg.mode==='form') return 'form_ready';
  ensure(cfg.mode==='upload' && cfg.agreementFor===cfg.sha && hash(await fs.readFile(cfg.source))===cfg.sha,
    'file_or_approval_changed');
  const filename=path.basename(cfg.source);
  await page.setInputFiles('input[type=file][name=vid]',[cfg.source]);
  await page.waitForFunction(()=>/视频上传成功|上传失败|上传异常/.test(document.body.innerText),undefined,{timeout:75000});
  ensure(await page.evaluate(file=>document.body.innerText.includes('视频上传成功') &&
    document.body.innerText.includes(file), filename), 'upload_failed');
  await page.waitForFunction(index=>{
    for(let el=document.querySelector('input[name=vid]');el;el=el.parentElement) {
      for(let vm=el.__vue__;vm;vm=vm.$parent) {
        if(vm.$options.name!=='mp-video-edit-form')continue;
        const c=vm.$refs.cover;
        return c.recommendCoverStatus==='normal' && !!c.recommendCovers?.[index-1] &&
          document.querySelectorAll('.cover__options__item img').length>=index;
      }
    }
    return false;
  },cfg.cover,{timeout:60000});
  const uploaded=await state(page);
  ensure(uploaded?.valid && uploaded.status===2 && uploaded.unchecked && uploaded.recs>=cfg.cover,
    'video_not_ready');
  ensure(await page.evaluate(({title,cover,stem})=>{
    const input=document.querySelector('input[name=title]');
    const form=document.querySelector('input[name=vid]').form;
    if(!input || form!==input.form || ![stem,title].includes(input.value)) return false;
    input.value=title;
    input.dispatchEvent(new Event('input',{bubbles:true}));
    for(let v=form;v;v=v.parentElement) {
      for(let vm=v.__vue__;vm;vm=vm.$parent){
        if(vm.$options.name==='mp-video-edit-form'){
          const c=vm.$refs.cover;
          if(vm.form.title!==title || !c.recommendCovers[cover-1] || c.recommendCoverStatus!=='normal')return false;
          c.onClickCover(cover);
          return true;
        }
      }
    }
    return false;
  },{title:cfg.title,cover:cfg.cover,stem:path.parse(filename).name}),'title_or_cover');
  const waitForCrop = async () => {
    await page.waitForFunction(()=>{
      const list=[...document.querySelectorAll('button')].filter(e=>
        e.innerText.trim()==='完成'&&e.getBoundingClientRect().width>0&&!e.disabled);
      if(list.length!==1)return false;
      const d=list[0].closest('.weui-desktop-dialog'),r=list[0].getBoundingClientRect();
      if(!d || !d.innerText.includes('封面预览') || !d.innerText.includes('视频消息封面'))return false;
      if(d.getAnimations({subtree:true}).some(a=>a.pending||a.playState==='running'))return false;
      const imgs=[...d.querySelectorAll('img')].filter(i=>i.getBoundingClientRect().width>0);
      const canvases=[...d.querySelectorAll('canvas')];
      return imgs.length>=3 && imgs.every(i=>i.complete&&i.naturalWidth>0&&i.naturalHeight>0)
        && canvases.length>=1 && canvases.every(c=>c.width>0&&c.height>0)
        && document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)?.closest('button')===list[0];
    },undefined,{timeout:18000});
  };
  let confirmed=false;
  for(let n=1;n<=2;n++) {
    await waitForCrop();
    // Use only the visible button inside the cover editor; more than one
    // button on this page has the accessible name 完成.
    await page.click('loc=role:button[name="完成"]',{label:'确认选中的短片封面和默认裁剪'});
    confirmed=await page.waitForFunction(()=>!document.body.innerText.includes('封面预览')
      && !!document.querySelector('.cover__preview'),undefined,{timeout:5500}).catch(()=>false);
    if(confirmed) {
      break;
    }
    // A second confirmation is permitted only for the still-open, idle,
    // unchanged crop editor. Never repeat the upload or save requests.
    const idle=await page.evaluate(({title,cover})=>{
      let v=document.querySelector('input[name=vid]');
      for(;v;v=v.parentElement) {
        for(let vm=v.__vue__;vm;vm=vm.$parent) {
          if(vm.$options.name!=='mp-video-edit-form')continue;
          const c=vm.$refs.cover;
          return vm.form.title===title && !vm.form.agree && vm.videoStatus===2 &&
            !!c.editCoverDialog.isShow && c.editCoverIdx===cover && !c.coverLoading &&
            !document.querySelector('.cover__preview') && document.body.innerText.includes('封面预览') &&
            !/上传失败|请求失败|验证码/.test(document.body.innerText);
        }
      }
      return false;
    },{title:cfg.title,cover:cfg.cover});
    ensure(idle,'ambiguous_crop');
  }
  ensure(confirmed,'crop_not_confirmed');
  await page.waitForFunction(()=>{
    const x=document.querySelector('.cover__preview');
    return x && x.innerText.includes('重新选择') && !/上传中|失败/.test(x.innerText) &&
      [...x.querySelectorAll('img')].filter(e=>e.naturalWidth>0).length===3 &&
      !x.querySelector('.cover__preview__toolbox__btn_disabled');
  },undefined,{timeout:36000});
  await guard(lib,page);
  const phase=await state(page);
  ensure(phase?.valid && phase.title===cfg.title && phase.unchecked && !phase.inProgress &&
    phase.status===2 && phase.coverCount===3, 'before_consent');
  await page.click('label.video-setting__footer-link i.weui-desktop-icon-checkbox',
    {label:'按本素材的明确授权确认视频协议'});
  await guard(lib,page);
  const ready=await state(page);
  ensure(ready?.valid && ready.title===cfg.title && ready.consent && !ready.inProgress &&
    ready.status===2 && ready.saveEnabled && ready.coverCount===3, 'before_save');
  // Ordinary validated save only. Never retry a save or an upload.
  ensure(await page.evaluate(title=>{
    for(let v=document.querySelector('input[name=vid]');v;v=v.parentElement){
      for(let vm=v.__vue__;vm;vm=vm.$parent){
        if(vm.$options.name!=='mp-video-edit-form') continue;
        const original=[...document.querySelectorAll('input[type=checkbox]')].filter(e=>e.getBoundingClientRect().width>0)[0];
        if(vm.form.title!==title || !vm.form.agree || vm.isSaveBtnDisabled ||
           vm.isSaveBtnLoading || vm.isSaveBtnLoading2 || vm.videoStatus!==2 ||
           !vm.isAddVideo || !original || original.checked || !vm.$refs.cover.validate())return false;
        vm.polosave(false);
        return vm.whichBtnClicked==='save';
      }
    }
    return false;
  },cfg.title),'save_unverified');
  await page.waitForFunction(title=>document.body.innerText.includes(title) &&
    !document.querySelector('input[name=title]'),cfg.title,{timeout:24000});
  return 'save_requested';
}

async function run() {
  const task=await taskSpace(cfg.space);
  const lib=await task.newPage();
  let form;
  let done=false;
  try {
    await enter(lib);
    const status=await inspect(lib);
    if(cfg.mode==='audit') return status;
    form=await openForm(lib);
    const result=await upload(lib,form);
    done=true;
    return result;
  } finally {
    // On an ambiguous upload keep the form available for inspection.
    if(form && (done || cfg.mode==='form') && form.openedBy==='agent') await form.close().catch(()=>{});
    if(lib.openedBy==='agent') await lib.close().catch(()=>{});
  }
}

try {
  console.log('video-result '+JSON.stringify({status:await run()}));
} catch (error) {
  console.log('video-result '+JSON.stringify({status:'blocked',code:error?.stage||'browser_unknown'}));
}
