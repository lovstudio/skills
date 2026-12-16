# 流水线：命令、产物与目录

`S=$SKILL_DIR/scripts`，`K=<口播技能目录>/scripts`，`EP` = 口播技能的集目录，`$PY` = 口播技能的持久 venv（finish.py 需要 mlx-whisper）。

## 目录

```text
EP/
├── work/
│   ├── script.json            口播技能的脚本（逐句台词与事实），本 Skill 只读
│   ├── promo-spec.md          产品简报、决策表、tokens、数据口径、刻意偏离（Step 1 写，交付前补）
│   ├── promo.json             镜头规格：theme、shots、chapters、callouts、sounds、sfx（Step 3）
│   ├── promo-review-v0.x.md   独立终检首轮与复核记录（Step 8）
│   └── remotion/
│       ├── src/sc/            本 Skill 的外壳与镜头库（setup_promo.py 安装）
│       └── public/
│           ├── promo/         产品素材、脱敏后的截图、SOURCES.json
│           ├── promo/sfx/     CC0 音效、audio-manifest.json、FREESOUND-CREDITS.md
│           └── data/          timeline-base.json（口播原时间线）、timeline.json（带 sc）
├── deliverables/v0.x/         成片、-nobgm 成片、两比例封面
└── qc/                        report、联系表、手机预览
```

## 命令顺序

1. 口播技能建集、写脚本、过 `check_script.py`；需要样片时走它的 TTS → align → setup_project → build → mix。
2. 读官网 tokens（references/tokens.md）→ 写 `work/promo-spec.md` 与 `promo.json` 的 `theme`。
3. 报批 → 下载素材到 `public/promo/` → 脱敏：
   ```bash
   python3 $S/redact.py grid  IN.png /tmp/grid.png --step 100        # 先叠网格定位
   python3 $S/redact.py blur  IN.png OUT.png --box X0 Y0 X1 Y1        # 价格、余额、账号
   python3 $S/redact.py erase IN.png OUT.png --row Y0 Y1 --cut X0 X1 --fill-from X
   python3 $S/redact.py decolor IN.png OUT.png                        # 去掉截图上原有的红框
   ```
4. 写 `promo.json` 的 `shots / chapters / callouts`（references/scene-catalog.md）。
5. 安装外壳、生成时间线、类型检查：
   ```bash
   python3 $S/setup_promo.py EP
   python3 $S/make_timeline.py EP
   (cd EP/work/remotion && npx tsc --noEmit)
   ```
6. 自检静帧（每镜三帧）：`npx remotion still src/index.ts Short out.png --frame=N --scale=0.5`；
   批量时先 `npx remotion bundle src/index.ts --out-dir B` 再对 `B` 跑 still，省掉重复打包。
7. 音效：检索 → 报批 → 下载 → 写 `sounds / sfx`（references/sound.md）→ 重跑 make_timeline → 混音：
   ```bash
   python3 $S/sfx_source.py search "paper slide" --max-duration 1 --limit 6 --output /tmp/slide.json
   python3 $S/sfx_source.py get fs:ID1 fs:ID2 --out-dir EP/work/remotion/public/promo/sfx
   python3 $S/promo_audio.py EP            # 需要口播技能 mix.py 已生成 public/audio/mix.m4a
   ```
8. 渲染与质检（封面 `cover.json` 加 `"style": "sc"` 与 `"theme"`）：
   ```bash
   $PY $K/finish.py EP --name NAME --version v0.x
   python3 $S/package.py EP --name NAME --version v0.x --preview
   ```
   finish.py 的质检依赖 mlx-whisper，必须用口播技能的持久 venv；只重跑质检用 `--skip-render`。
9. 终检：`python3 $S/review_brief.py EP --name NAME --version v0.x` → 审查 Agent → 修复 → 复核 → 交付说明。

## 时间线约定

- `timeline-base.json` 是口播技能 build.py 的原时间线，首次运行时保存，之后 make_timeline 永远从它读；口播重新 build 后，
  删掉 `timeline-base.json` 再跑 make_timeline。
- `timeline.json` 带 `sc` 时，Remotion 的 `Short` 合成渲染本 Skill 的外壳；去掉 `sc` 即回到口播原版。
- 时间线里的帧号都是绝对帧；`promo.json` 里只写相对偏移，换配音或重剪后重跑 make_timeline 即可全部重对。
