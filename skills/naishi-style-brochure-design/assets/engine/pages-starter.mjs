// 起步页：演示六种页型（封面、照片墙、总览、方法、报价、封底），文字都是写法说明，不是成稿。
// 只用来确认引擎、Logo、二维码与导出链路跑通，并给真实页面当写法参考；正式内容写进新的 pages-*.mjs，
// 在 pages.mjs 的 PAGES 里替换掉本模块。run_gates.py 发现本模块仍在 PAGES 里时判为不通过。
export default (ctx) => {
  const { C, M, CW, brand, logoDark, config, img, t, f, card, pill, chip, hd, lead, lab, ct, cb, stat, row, sec, qrCard, page } = ctx;
  const qr = brand.qr || {};

  // 照片位：正式稿换成 ph('文件名.jpg', x, y, w, h, '50% 50%')，文件放在 assets/
  const slot = (x, y, w, hh, label, r = 20) =>
    `<div class="abs" style="left:${x}px;top:${y}px;width:${w}px;height:${hh}px;background:${C.card};border-radius:${r}px"></div>${t(label, x, y + hh / 2 - 11, w, 14, 22, `text-align:center;color:${C.mute}`, 'nw')}`;

  // ---------- 01 封面：一行双色标题，下面大留白，再接品牌行与一张大照片 ----------
  const cover = {
    file: '01-cover.png',
    notes: '起步页：封面。正式稿用一行话说清品牌为谁做什么，后半句用强调色；下面换成一张最能代表品牌的现场照片。',
    html: `<section class="slide">
      ${t(`<span class="sb" style="color:${C.ink}">${brand.name || ''}</span> · 品牌手册 ${config.edition || ''}`, M, 62, 600, 18, 26, `color:${C.sub};letter-spacing:.06em`, 'nw')}
      <h1 class="abs lt nw" style="left:${M}px;top:112px;font-size:50px;line-height:66px;letter-spacing:.01em">一行话说清品牌 <span style="color:${C.oh}">为谁做什么</span></h1>
      <div class="abs" style="left:${M}px;top:488px;display:flex;align-items:center;gap:14px">${brand.site ? pill(brand.site) : ''}<div class="nw" style="font-size:17px;line-height:32px;color:${C.ink}">${brand.tagline || ''}</div></div>
      ${img(logoDark, `position:absolute;right:${M}px;top:476px;height:56px`)}
      ${slot(M, 552, CW, 458, '封面照片 940 × 458', 24)}
    </section>`,
  };

  // ---------- 02 照片墙：3 × 3 圆角照片，正中一格换成一句话和网址胶囊 ----------
  const gx = [70, 389, 708];
  const gy = [124, 423, 722];
  const PH = 240;
  const wall = Array.from({ length: 9 }, (_, i) => {
    const x = gx[i % 3];
    const y = gy[Math.floor(i / 3)];
    if (i === 4)
      return `<div class="abs" style="left:${x}px;top:${y}px;width:302px;height:${PH}px">
        ${t(`正中一格放<span style="color:${C.ot}">一个数字</span><br>和一句带得走的话`, 0, 50, 302, 27, 42, 'text-align:center', 'sb')}
        ${brand.site ? `<div class="abs" style="left:0;top:158px;width:302px;display:flex;justify-content:center">${pill(brand.site)}</div>` : ''}
      </div>`;
    const no = i < 4 ? i + 1 : i;
    return `${slot(x, y, 302, PH, '照片 302 × 240')}${chip(`场次 0${no} · 城市 · 年月`, x + 12, y + PH - 40)}${t(`第 ${no} 张照片的一行图注`, x + 2, y + PH + 10, 300, 17, 24, '', 'sb nw')}`;
  }).join('');
  const scenes = page({
    n: 2,
    file: '02-wall.png',
    notes: '起步页：照片墙。八张现场照片各配一个场次胶囊和一行图注，正中一格放一个数字和一句话。照片要是真实现场，图注写当时的主题。',
    body: wall,
    src: '页脚写来源与口径：照片出自哪些场次，数字截至哪一天。',
  });

  // ---------- 03 总览：两行标题 + 导语 + 一张照片 + 深色数字条 + 五张服务卡 ----------
  const pillars = [
    [70, 700, 302, 148, '01 · 标签', '第一项服务', '两行以内说清形式<br>和交付物', 'card'],
    [389, 700, 302, 148, '02 · 标签', '第二项服务', '两行以内说清形式<br>和交付物', 'card'],
    [708, 700, 302, 148, '03 · 标签', '第三项服务', '浅色强调底用来<br>标出其中一项', 'tint'],
    [70, 864, 462, 124, '04 · 标签', '第四项服务', '宽卡片写一行说明', 'card'],
    [548, 864, 462, 124, '05 · 标签', '第五项服务', '重点卡片一页只用一张', 'deep'],
  ]
    .map(([x, y, w, hh, l, title, body, kind]) =>
      kind === 'deep'
        ? card(x, y, w, hh, `${lab(l, C.deepLab)}${ct(title, C.white)}${cb(body, C.white)}`, { bg: C.deep })
        : card(x, y, w, hh, `${lab(l)}${ct(title)}${cb(body)}`, { bg: kind === 'tint' ? C.tint : C.card })
    )
    .join('');
  const dstat = (i, html) => `<div class="abs" style="left:${i * 235}px;top:22px;width:235px;text-align:center">${html}</div>`;
  const dark = { color: C.white, ucolor: C.ol, ccolor: C.dim };
  const overview = page({
    n: 3,
    file: '03-overview.png',
    withPill: true,
    notes: '起步页：总览。一页看懂品牌：两行标题给结论，导语交代来历，四个数字给证据，五张卡片对应后面的五个章节。',
    body: `
      ${hd('第一行说做的事', '第二行说交给谁')}
      ${t('导语三行以内：品牌由谁创办、靠什么起步、现在把什么交给谁。数字和头衔只写查得到出处的。', M, 292, 548, 17, 30, `color:${C.sub}`)}
      <div class="abs" style="left:${M}px;top:400px;width:548px">
        ${f(`<span class="sb" style="color:${C.ink}">业务一</span>　一行说明，带一个数字。`, 16, 27, `color:${C.sub}`)}
        ${f(`<span class="sb" style="color:${C.ink}">业务二</span>　一行说明，带一个数字。`, 16, 27, `color:${C.sub};margin-top:8px`)}
        ${f(`<span class="sb" style="color:${C.ink}">业务三</span>　一行说明，带一个数字。`, 16, 27, `color:${C.sub};margin-top:8px`)}
      </div>
      ${slot(646, 296, 364, 250, '照片 364 × 250')}
      ${card(M, 572, CW, 112, `${dstat(0, stat('00', '期', '第一个数字的说明', dark))}${dstat(1, stat('000', '个', '第二个数字的说明', dark))}${dstat(2, stat('0', '万', '第三个数字的说明', { ...dark, pre: '约 ' }))}${dstat(3, stat('00', '家', '第四个数字的说明', dark))}`, { bg: C.ink, pad: '0' })}
      ${pillars}`,
    src: '页脚写来源与口径：数据来自哪里、截至哪天，照片拍于何时何地。',
  });

  // ---------- 04 方法：四步链条 + 四张做法卡 + 深色结论条 ----------
  const chain = ['第一步', '第二步', '第三步', '第四步']
    .map((title, i) =>
      card(M + i * 239, 372, 223, 196, `${f(`0${i + 1}`, 26, 32, `color:${C.ot}`, 'n')}${ct(title, C.ink, 8)}${cb('三行以内，<br>写这一步做什么、<br>留下什么。')}`, { bg: i === 3 ? C.tint : C.card, pad: '22px 20px' })
    )
    .join('');
  const ways = ['做法一', '做法二', '做法三', '做法四']
    .map((title, i) => card(M + (i % 2) * 478, 628 + Math.floor(i / 2) * 134, 462, 118, `${f(title, 19, 28, '', 'sb')}${cb('两行以内：先说怎么做，<br>再说为什么这样做。', C.sub, 6)}`, { pad: '20px 24px' }))
    .join('');
  const method = page({
    n: 4,
    file: '04-method.png',
    notes: '起步页：方法。上面四步讲事情怎么从头走到尾，下面四张卡讲做事的原则，最后一条深色条放这一页最想让人记住的话。',
    body: `
      ${hd('第一行说起点', '第二行说落点')}
      ${lead('导语两行以内，把这一页的结论先说出来。<br>后面的卡片只负责给证据。', 286, 800)}
      ${chain}
      ${sec('做事方式', M, 590)}
      ${ways}
      ${card(M, 900, CW, 86, f(`结论条放一句话，<span style="color:${C.ol}">关键词</span>用浅强调色。`, 21, 30, `color:${C.white};text-align:center`, 'sb'), { bg: C.ink, pad: '28px 24px' })}`,
    src: '页脚写来源与口径。',
  });

  // ---------- 05 报价：三档价格卡 + 流程编号行 + 深色备注条 ----------
  const plans = [
    ['入门', '第一档名称', '0,000', '元 / 次', '一句话说清这一档交付什么。', 'card'],
    ['进阶', '第二档名称', '00,000', '元 / 期', '写明周期、形式和验收方式。', 'tint'],
    ['深度', '第三档名称', '00,000', '元起', '重点档用深色卡片。', 'deep'],
  ]
    .map(([l, title, num, unit, body, kind], i) => {
      const deep = kind === 'deep';
      const inner = `${lab(l, deep ? C.deepLab : C.ot)}${ct(title, deep ? C.white : C.ink)}<div style="margin-top:26px">${stat(num, unit, '价格口径写在这里', deep ? { color: C.white, ucolor: C.deepLab, ccolor: C.white } : {})}</div>${cb(body, deep ? C.white : C.sub, 22)}`;
      return card(M + i * 319, 372, 302, 300, inner, { bg: deep ? C.deep : kind === 'tint' ? C.tint : C.card, pad: '26px 24px' });
    })
    .join('');
  const steps = ['沟通需求', '确认方案', '交付', '复盘']
    .map((title, i) => row(M + (i % 2) * 478, 738 + Math.floor(i / 2) * 88, 462, 76, `0${i + 1}`, title, '一行说明这一步谁来做、多久完成。'))
    .join('');
  const offer = page({
    n: 5,
    file: '05-offer.png',
    notes: '起步页：报价。三档价格并排，重点档用深色；下面四步讲合作流程。价格、周期和包含内容以对外确认过的口径为准。',
    body: `
      ${hd('三档合作方式', '按需要的深度选')}
      ${lead('导语写清三档之间的区别，以及报价是否含税、含不含差旅。', 286, 800)}
      ${plans}
      ${sec('合作流程', M, 700)}
      ${steps}
      ${card(M, 918, CW, 70, f('备注条：写清报价有效期，或一句下一步怎么开始。', 19, 30, `color:${C.white};text-align:center`, 'sb'), { bg: C.ink, pad: '20px 24px' })}`,
    src: '页脚写来源与口径：报价出自哪份文件、截至哪天。',
  });

  // ---------- 06 封底：联系渠道编号行 + 二维码卡片 + 深色品牌卡 ----------
  const channels = [
    ['官网', brand.site || '写官网地址'],
    ['公众号', '写公众号名称'],
    ['商务合作', '写可以公开的联系方式'],
  ]
    .map(([title, desc], i) => row(M, 372 + i * 88, CW, 76, `0${i + 1}`, title, desc))
    .join('');
  const codes = [
    qr.official ? ['official', qr.official, '扫码关注', '官方账号'] : null,
    qr.personal ? ['personal', qr.personal, '扫码联系', '商务合作'] : null,
  ].filter(Boolean);
  const qrs = codes.map(([id, file, title, text], i) => qrCard(M + i * 194, 774, id, file, title, text)).join('');
  const bx = M + codes.length * 194;
  const back = page({
    n: 6,
    file: '06-back.png',
    notes: '起步页：封底。只放官方渠道与可以公开的联系二维码，不写个人手机号、邮箱或微信号。',
    body: `
      ${hd('把下一步说清楚', '怎么联系，聊什么')}
      ${lead('封底只放官方渠道与可以公开的联系二维码。', 286, 800)}
      ${channels}
      ${codes.length ? sec('扫码联系', M, 730) : ''}
      ${qrs}
      <div class="abs" style="left:${bx}px;top:774px;width:${M + CW - bx}px;height:236px;background:${C.ink};border-radius:20px">
        ${t(brand.name || '', 28, 34, 400, 28, 40, `color:${C.white}`, 'sb nw')}
        ${t(brand.tagline || '', 28, 84, 400, 16, 26, `color:${C.dim}`, 'nw')}
        ${t([brand.site, config.edition].filter(Boolean).join(' · '), 28, 176, 400, 15, 24, `color:${C.ol}`, 'nw')}
      </div>`,
  });

  return [cover, scenes, overview, method, offer, back];
};
