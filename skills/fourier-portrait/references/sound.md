# Sound: music bed, effects and mix

## Music

Music is chosen or generated for each film; never synthesize it in code. `scripts/bgm.py` calls
Google Lyria 3 Pro through OpenRouter (about $0.08 per track, observed 2026-11). State the price
before the first call, generate two candidates from one brief, and keep the ledger.

Brief template (shots of the default timeline, about 50–55 s):

```text
Instrumental <style>, about 55 seconds, 100 BPM, no vocals, no lyrics, no spoken words.
Mood: mysterious, precise, awe-inspiring, mathematical. <instruments>.
Structure: 0 to 4 seconds sparse soft pad with a quiet ticking pulse; 4 to 20 seconds a steady
pattern that gradually layers in; 20 to 28 seconds pulls back to a suspended, airy texture;
28 to 37 seconds builds into a riser; one big warm impact at 37 to 38 seconds with full chords;
38 to 46 seconds sustained and glowing; 46 to 55 seconds gentle resolution ending cleanly.
```

Lyria follows the shape but not the seconds. The script finds the main drop (the largest level step
in the later half that reaches the track's loud sections) and scales the stage durations, within
0.7×–1.5×, so the reveal impact lands on it. Observed: a candidate went silent at 35.5–38.2 s,
swelled, and dropped at 41.5 s; the final narration line then sat in the silence and the impact hit
the drop. Prefer the candidate whose drop comes after a clear build; check `report.impact_at`.

## Effects

Synthesized from the timeline cues, so they stay locked to the picture: intro whoosh and scan hum,
chain spawn pop, a glassy tick per stage, counter-roll ticks, zoom whooshes, a riser that ends
exactly on the impact, a sub boom with a short shimmer, a whoosh on the reveal wipe, and blips as
the card items appear. One short reverb glues them.

## Mix and acceptance

- Narration at −18 dBFS RMS per line; music bed at −22 dBFS RMS; effects at 0.8.
- Music and effects duck under each line by at least 9 dB and as much as needed (down to −24 dB) for
  the line to sit 12 dB over them, starting 250 ms before the line.
- Master: `loudnorm` to −14 LUFS, true peak −1.5 dBTP; 2 s music fade at the end.
- Report fields: `audio.voice_over_rest_db` (each line ≥ 10 dB), `loudness_summary`,
  `silent_tail_seconds` (≤ 1). These are measurements, not a listening test; say so.
