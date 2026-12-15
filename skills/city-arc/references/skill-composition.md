# Skill Group Composition

## Nearby Skills Inspected

通用剪辑 lov-media-creator 负责多片型合成与媒体质检，lov-motion-media-creator 负责分章图志，lov-documentary-media-creator 依赖人物或历史与原话，lov-media-cloner 从外部样本提炼风格。lov-prompt-distiller 交付独立提示词，lov-media-publisher 负责渠道投稿。

## Atomic Handoffs

上游可交来已有来源记录的录音与镜头。核心 lov-city-arc 拥有弧线、节奏、逐镜音效、题名和实片的最终验收。lov-branding-consistency 只审可见短文案及可读性。按需让剪辑器接收逐镜表与媒体，返回可解码的母片。仅在授权后再将审定的影片、署名及发布文案交给独立发布流程，渠道状态由该流程核验。

## Overlap Decisions

通用工具可调度素材与合成，但没有用切点前后的同一条实物轮廓验收每个转场的要求。仅复刻某位作者、生成通用提示词或做地图动画分别走相邻能力。无需引入它们的账户、样本或运行时。

## Composition Decision

Single Skill。录音、弧线、题名和判断共享一条时间轴。Python 工具只产出供导演核对的证据。剪辑器可替换。除显式声明的文字审校依赖外，无外部 Skill 运行依赖。
