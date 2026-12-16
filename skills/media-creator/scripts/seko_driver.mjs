/** Called inside ego-browser nodejs with a previously inspected task space. */
export async function run(cfg) {
  const report = state => console.log('SEKO_STATE '+JSON.stringify({
    state,space:cfg.space,page:cfg.page,canvas_verified:false
  }));
  const editor = '[role="textbox"][contenteditable="true"][aria-label*="描述你的想法"]';
  const tab = '[data-tour="explore-tour-agent-tab"]';
  const send = '.rounded-full.pointer-events-auto > div[data-slot=tooltip-trigger]';
  const norm = s => s.replace(/\s+/g,' ').trim();
  const fs = await import('node:fs/promises');
  let reserved = false;
  try {
    const task = await taskSpace(cfg.space);
    const page = task.page(cfg.page);
    const atEntry = async () => {
      const url = new URL(await page.url());
      return url.origin === 'https://seko.sensetime.com' &&
        ['/explore','/explore/','/'].includes(url.pathname);
    };
    if (await page.url() === 'about:blank') await page.goto(cfg.entry);
    if (!await atEntry()) return report('inspect_existing_page');
    const snapshot = await page.snapshot();
    if (/手机登录|请输入您的验证码|text "登录"/.test(snapshot)) return report('login_required');
    if (!snapshot.includes('创作 Agent') || !snapshot.includes('无限画布')) return report('inspect_entry');
    const probe = () => page.evaluate(sel => {
      const visible = x => x && x.getBoundingClientRect().width>0;
      const el = [...document.querySelectorAll(sel)].filter(visible);
      const modal = [...document.querySelectorAll('dialog[open],[role=dialog]')].some(visible);
      const login = [...document.querySelectorAll('button')].some(b => visible(b) && b.innerText.trim()==='登录');
      return {modal,login,ready:el.length===1,text:el.length===1?el[0].innerText:''};
    }, editor);
    let state = await probe();
    if (state.login) return report('login_required');
    if (state.modal) return report('inspect_dialog');
    if (!state.ready) {
      await page.click(tab);
      await page.waitForSelector(editor,{timeout:8000});
      state = await probe();
    }
    if (!state.ready || state.modal || state.login || !await atEntry()) return report('inspect_entry');
    if (norm(state.text) && norm(state.text)!==norm(cfg.brief)) return report('preserve_draft');
    const existing = await fs.stat(cfg.receipt).catch(e => {
      if (e.code!=='ENOENT') throw e;
    });
    if (existing) return report('inspect_prior_attempt');
    if (!norm(state.text)) {
      await page.click(editor);
      if (!await page.evaluate(sel=>document.activeElement.matches(sel), editor)) return report('inspect_editor');
      await page.keyboard.insertText(cfg.brief);
    }
    state = await probe();
    if (norm(state.text)!==norm(cfg.brief)) return report('inspect_draft');
    if (cfg.mode!=='send') return report('draft_in_seko');
    if (state.modal || state.login || !await atEntry()) return report('inspect_entry');
    const scoped = await page.evaluate(({send,editor})=>{
      const matches = document.querySelectorAll(send);
      return matches.length===1 && matches[0].parentElement.parentElement.parentElement.contains(document.querySelector(editor));
    },{send,editor});
    if (!scoped) return report('inspect_send_control');
    await page.hover(send);
    const controls=await page.snapshot();
    if (!/text "发送"/.test(controls) || !/Cmd\/Ctrl \+ Enter/.test(controls)) return report('inspect_send_control');
    const localCost=await page.evaluate(selector=>{
      const editor=document.querySelector(selector);
      return editor?.parentElement?.parentElement?.parentElement?.innerText?.replace(editor.innerText,'')||'';
    },editor);
    if (/积分|支付|扣费|费用|消耗|充值|credits?\b/i.test(localCost)) return report('inspect_cost');
    state=await probe();
    if (state.modal || state.login || norm(state.text)!==norm(cfg.brief) || !await atEntry()) return report('inspect_draft');
    // Reserve before the click. A timeout must not cause a second generation.
    await fs.writeFile(cfg.receipt,JSON.stringify({sha:cfg.sha,space:cfg.space,page:cfg.page,
      attempted_at:new Date().toISOString()}),{flag:'wx',mode:0o600});
    reserved=true;
    await page.click(send);
    report('check_native_result');
  } catch(e) {
    report(reserved?'inspect_prior_attempt':e.code==='EEXIST'?'inspect_prior_attempt':'inspect_browser');
  }
}
