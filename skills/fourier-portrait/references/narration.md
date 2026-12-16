# Narration, captions and the call-to-action card

All three are audience-visible copy: draft them for the viewer who is scrolling, run them through
`lov-branding-consistency`, and keep every claim checkable.

## narration.json

```json
{
  "rate": 8,
  "speaker": "zh_male_jieshuoxiaoming_uranus_bigtts",
  "lines": [
    {"anchor": "intro",  "text": "一张照片，能只用旋转的圆画出来吗？"},
    {"anchor": "idea",   "text": "任何一条闭合曲线，都能用一串旋转的圆来逼近。"},
    {"anchor": "detail", "text": "圆越多，细节越多。"},
    {"anchor": "zoom",   "text": "放大看，越小的圆，转得越快。"},
    {"anchor": "final",  "text": "{N} 个圆，误差只剩 {ERR}%。", "say": "{N_ZH}个圆，误差只剩百分之{ERR_ZH}。"},
    {"anchor": "reveal", "text": "这就是傅里叶级数。"},
    {"anchor": "cta",    "text": "想用你的照片也做一条？在 Example.AI 搜「产品名」。", "say": "……在 Example AI，搜产品名。"}
  ]
}
```

- `text` is the caption; `say` (optional) is what the TTS reads. Use `say` for brand names with
  dots, numbers and symbols, which TTS reads literally.
- Placeholders: `{N}` final circle count, `{ERR}` final error in percent with two decimals,
  `{N_ZH}` / `{ERR_ZH}` their Chinese readings. They are filled from the computed result, so the
  spoken number always matches the HUD.
- Anchors: `intro` 0.4 s · `idea` stage 2 · `detail` stage 6 · `zoom` inside the slow-motion shot
  (complex mode only) · `final` last stage · `reveal` 2.8 s after the drawing ends, once the impact
  has decayed · `cta` card. A line starts at its anchor or 0.3 s after the previous line, and the
  card stays up 1.6 s past the last line. Lines with an anchor that does not exist are skipped.
- Keep each line under about 26 characters; captions wrap to two rows at punctuation.

## Facts the default lines rely on

- “任何一条闭合曲线都能用一串旋转的圆来逼近”: a closed curve is a periodic complex function,
  and its Fourier series converges to it in mean square. Say “逼近”, not “等于”.
- “越小的圆，转得越快”: terms are sorted by radius, and the radius falls roughly as k^-1.5 with
  frequency k, so the small circles near the pen are the fast ones. The report prints the fitted
  exponent.
- The error is the relative L2 distance between the reconstruction and the traced path.

## Call-to-action card

`--cta-name`, `--cta-name-en`, `--cta-line` (what the viewer gets), `--cta-url` (short text form)
and `--cta-qr` (full URL in the QR code). The QR code is dark-on-white for reliable scanning.

Keep commercial information out of the video: no membership, price, discount, paid-only or other
sales labels on the card, in captions or in narration. The landing page carries access and pricing.
`--cta-badge` is for neutral labels only (for example a series name) and is usually left empty.
Leave out install commands and implementation details too: short-video viewers act on a name, a
link or a search term.

Point the URL and QR code at a domain the target audience can open quickly. For mainland Chinese
platforms (WeChat Channels, Xiaohongshu, Douyin, Bilibili) check the page from a mainland network
without a proxy before rendering; use the brand's domestic domain when it serves the same page.

## One cut per diversion policy

Platforms differ on pointing viewers somewhere else, so one cut with a card does not fit all of
them. Decide per target platform before rendering, and render one file per policy:

- **Xiaohongshu: no card.** It forbids directing viewers to other platforms or sites. Its cut has
  no QR code, no URL and no “search for X on Y” line, whether in the picture, the captions or the
  narration, and the post copy follows the same rule. The account's own logo stays.
- **Other platforms**: check the platform's current rules on off-platform links and QR codes. When
  in doubt, use the no-card cut; it loses only the last few seconds.

To render the no-card cut, leave out every `--cta-*` flag. The `cta` anchor then does not exist and
the `cta` narration line is skipped, so one `narration.json` serves both cuts and the cached lines
cost nothing extra. The cut is about 7 s shorter; the reveal still lands on the music drop.

Name the files by policy (for example `…-无导流.mp4`), not by platform, so one file can serve several
platforms without tripping a publisher's cross-platform file-name check.
