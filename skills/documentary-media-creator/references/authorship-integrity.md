# Authorship Integrity Contract

Use this contract when `metadata.content_class` is `authored-prose`. It governs
essays, articles, reports, scripts, letters, and other prose where the writer's
reasoning and editorial choices are part of the deliverable.

## Authorship ledger

Before drafting, record:

- `source_question`: the real question or tension behind the piece;
- `author_positions`: claims explicitly supplied or approved by the user;
- `firsthand_evidence`: experiences, observations, decisions, and emotions that
  are safe to write in the first person;
- `editorial_decisions`: what to foreground, omit, defer, or leave unexplained;
- `counterevidence`: facts and interpretations that complicate the main claim;
- `open_questions`: uncertainty that should survive the draft;
- `preserve_verbatim`: quotations, transcripts, legal text, names, numbers, and
  identifiers that must not be paraphrased;
- `forbidden_inventions`: experiences, motives, facts, quotations, and causal
  links the Skill must not add.

## Discourse audit

Inspect the draft before surface polishing:

1. thesis provenance — trace each major claim to evidence or an explicit author
   decision;
2. causal compression — reject neat explanations that collapse a complex process
   without support;
3. counterevidence survival — preserve meaningful exceptions and alternatives;
4. closure pressure — do not resolve more than the evidence permits;
5. reader inference budget — leave room for readers to connect supported ideas;
6. structural asymmetry — let the material determine section size and order;
7. author decision trace — show why a fact, example, or boundary mattered.

## Boundaries

- Do not fabricate personal noise, false starts, typos, memories, or emotional
  confession to simulate humanity.
- Do not force every piece into conflict, reversal, open ending, or human-values
  uplift. Those are options only when the material supports them.
- Do not treat surface metrics or detector scores as authorship proof.
- For `verbatim`, preserve source text. For `microcopy`, optimize clarity and
  brand fit. For `deterministic-output`, validate correctness and completeness.

## 纪录短片的补充约定

旁白稿、片名、画面上的字和发布文案都是署名的文字，适用上面的全部条目。影像和录音带来几条额外的约束。

### 账本里各项在这里指什么

- `source_question`：选题五问里的那个观众的问题。
- `author_positions`：作者明确说过或批准过的判断。片子的立场只来自这里，不来自素材的剪法。
- `firsthand_evidence`：作者没有亲历片中的事，这一项通常为空。不要为了显得在场而写第一人称的见闻。
- `preserve_verbatim`：每一句原声、每一个数字、每一个人名和职位。原声的中文字幕是翻译，译文和原文一起留存。
- `forbidden_inventions`：人物的内心活动、没有录音的引语、把先后发生的两件事写成因果、把质问写成认定。
- `counterevidence`：被质问一方的回应；和主线不合的那几次；“不进旁白的说法”表。
- `open_questions`：查不清的事留在账本里，不在旁白里给一个答案。

### 剪辑也是陈述

- 把两句不同场合的话接在一起，等于替说话人造了一句话。不接。
- 把一个人的沉默或表情接在一句质问后面，要求那个镜头确实是那一刻的反应。别的时刻的反应镜头不借用。
- 镜头的先后会被观众读成因果。两件事只是先后发生时，旁白或字幕要把日期说清楚。
- 音乐会替片子表态。往下走的段落不配上扬的音乐，被质问的人出场时不配讥讽的音乐。

### 写法检查不等于作者性

`scripts/script_lint.py` 查的是口号、反转、对仗、冒号揭晓这类写法。0 处命中不说明这稿旁白是作者的判断，只说明没有踩已知的坑。顺序是先做上面的篇章审计，再跑写法检查。

### 不替片子拔高

结尾不必升华。片子回答了开头的问题就可以结束；回答不了，就停在最后一个事实上。
