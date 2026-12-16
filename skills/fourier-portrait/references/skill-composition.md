# Skill Group Composition

This record prevents adjacent Skills from becoming accidental duplicates or hidden
dependencies. Inspected 2026-11-21; revised for 0.2.0.

## Nearby Skills Inspected

| Skill | Routing contract | Relation |
| --- | --- | --- |
| `lov-media-crawler` | Downloads a known social-media link and verifies the media file | upstream atom (optional): fetches a reference clip the user wants to imitate |
| `lov-bw-portrait`, `lov-riso-portrait`, `lov-professional-portrait` | Redraw a photo into a styled still portrait with gpt-image-2 | not composed: they output stills from a generative model; this Skill needs a deterministic, identity-faithful line map |
| `lov-algo-viz-creator` | Interactive single-file HTML that steps through an algorithm | overlap in topic only: an interactive page, not a rendered video of a photo |
| `lov-koubo-media-creator` | Talking-head shorts: script gates, TTS stand-ins, Lyria music, mix | not composed at run time; its Seed-TTS and Lyria callers were adapted (same author, MIT) into `tts.py` and `bgm.py` so this Skill stays self-contained |
| `lov-media-creator` | Edits footage into publishable cuts with music, subtitles and covers | downstream atom (optional): takes the finished MP4 into a longer edit |
| `lov-media-publisher` | Publishes a local video to Channels, Bilibili or Xiaohongshu | downstream atom (optional), only on a separate publish request |
| `lov-branding-consistency` | Audience-visible copy gate | declared dependency for title, narration, captions and card |

## Atomic Handoffs

- **Reference clip** (optional): link → `lov-media-crawler` → verified MP4, used only for visual
  comparison. `lov-media-crawler` owns download verification.
- **Core**: photo (+ music track, narration lines, card fields) → `scripts/fourier_portrait.py` →
  1080×1920 MP4 with AAC audio, `report.json` and contact sheets. This Skill owns line-art quality,
  Fourier accuracy, picture/music sync, narration intelligibility and safe areas.
- **Longer edit** (optional): finished MP4 → `lov-media-creator`.
- **Publishing** (optional): finished MP4 → `lov-media-publisher` on an explicit request.

## Overlap Decisions

- Generative portrait Skills are not reused for the line art: redrawing can change identity details.
- Music and narration stay inside this Skill because they are timed to its own shot cues (drop
  alignment, zoom anchor, impact); handing a silent cut to another Skill would lose that timing.

## Composition Decision

Single Skill. Line art, path, Fourier analysis, rendering and sound share one timeline and produce
one outcome; none of the stages is useful on its own. Adjacent Skills stay optional and are
connected only through files.
