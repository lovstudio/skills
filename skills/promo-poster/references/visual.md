# 画面

## 怎么想

拿主句，到列出来的东西里找一样能替它说话的，再问三遍：

1. 能不能撑起整张图？
2. 二维码或主句能不能长在它上面？
3. 盖住名字，还认得出是谁家的吗？

| 主句 | 画面 | 用的是它的 |
| --- | --- | --- |
| 遇事不决，可问六爻 | 一枚铜钱占满，钱文铸成「掃碼起卦」，方孔里是二维码 | 物件 |
| （六个真问题） | 六条爻就是六个文本框，排出来正好是“未济”这一卦 | 结构 |
| 年前不宜辞职 | 六个字竖排，一个字对一条爻，变的那条爻和那个字一起变红 | 结构、结果 |
| 头一卦，分文不取 | 三枚真铜钱，第四枚只画虚线，写着「首卦免費」 | 物件 |
| 没有铜钱？手机上掷 | 手机从上沿探下来，铜钱从屏幕里飞出来 | 界面、动作 |
| 排盘不让 AI 碰 | 一张真的卦盘铺满，上下两句大字夹着它 | 结果 |
| 你的旧头像，还在老群里 | 群头像的九宫格占满，中间一格是二维码 | 结构 |
| 两分钟，找回 72 张 | 正好 72 张头像排成隧道 | 数字 |
| 只找你自己的 | 九宫格灰掉八格，只亮一格 | 规矩 |

大多不用生图：六爻那组六张里三张全是代码，头像那组三张全是代码。

## 颜色和字

- 一张一个底色，从主题里找：六爻用朱砂、宣纸、藤黄、青绿、陶土、墨黑。一组里深浅错开。
- 底色之外两三种颜色就够，强调色一张只用在一处。
- 古的、慢的、讲究的用宋体，快的、生活的、工具类的用黑体。字重用最粗的那一档，副句用中粗。
- 素底叠一层淡纸纹（`texture grain`，给 section 加 `grain`），不像屏幕截图。墨块用 `texture block`。

## 尺寸

都按 1080 宽算：

| 东西 | 尺寸 |
| --- | --- |
| 页边 | 64–72 px |
| 主句 | 88–160 px，尽量撑满一行 |
| 副句 | 36–52 px |
| 最小的字 | 30 px |
| 二维码 | 每个小格 7.5 px 以上，`qr` 命令会算好；底板留白是码宽的 14% |
| 字离二维码底板 | 24 px 以上 |

主句里的逗号占一整格，显得松，写成 `<em>，</em>` 收窄。

## 要生图的时候

只在两种情况生图：物件要看得见材质，又没有真照片。文字排版、二维码、产品界面、真人、现场都不生图。

1. **先画版样。** 在 `set.html` 里加一张 `<section class="p guide" id="g1" style="--w:1024px;--h:1024px;--bg:#fff">`，
   用色块画出物件的轮廓、位置和字形，`shot` 出来当参考图。
   形状和字归版样，材质和光归模型，这样笔画不会错。
2. **再生图。** 要透明底，一次一个物件：

   ```bash
   python3 "$SKILL_DIR/scripts/promo.py" draw <工作目录> a/coin.png --ref draft/g1.png --prompt-file coin.txt
   ```

   没有 `OPENROUTER_API_KEY` 就用宿主自带的生图工具，把图存进 `a/`。2048×2048 一张约 0.12 美元、一分钟。
3. **按位置摆。** 命令会打印物件占画面的比例，按这个算 `left`、`top`、`width`，不要凭眼睛。
4. **同一个物件出现两次，就再生成一个。** 提示词里写明这是另一枚：磨损、缺口、锈的位置不同。直接复用看得出来。

做铜钱用的提示词，换物件时照着这个结构写：

```text
Image 1 is a flat layout drawing of a Chinese cash coin. Turn it into a photorealistic macro museum photograph
of that exact coin as a genuine excavated cast-bronze coin, over a thousand years old.

Keep from the drawing, exactly: the straight-on top-down view; the coin's size and centring in the frame;
the width of the raised outer rim; the square hole at the same size; and the four relief characters in the same
positions with exactly the same strokes: 開 at the top, 元 at the bottom, 通 at the right, 寶 at the left.

Relief: shallow and flat-topped, the way a thin cast coin really wears, with crisp but slightly eroded shoulders
and small nicks. Not inflated, not tubular, not puffy, not like icing or moulded chocolate.

Metal: one continuous piece of aged bronze. Worn tops show a muted antique-brass sheen with fine hairline scratches;
the recessed field is darker, with sand-cast grain, pinholes and patches of malachite verdigris.
Colour and wear vary naturally. No bright yellow gold, no plastic, no glitter.

Light: one large soft key light raking in low from the upper left, thin bright edges, short crisp shadows.
Tack-sharp, real photographic micro-texture.

Background and the inside of the hole are fully transparent. No cast shadow, no table, no other objects,
no other text, no watermark.
```

五段：照着版样画什么 → 哪些一点不能动 → 形体 → 材质 → 光，最后写清楚不要什么。

## 踩过的坑

| 看到 | 原因和改法 |
| --- | --- |
| 浮雕鼓鼓的，像巧克力 | 提示词写明浅、平顶，并写上不要鼓、不要像巧克力 |
| 照片上蒙了一层脏 | 纸纹盖到照片上了：纸纹在底色之上、照片之下，`base.css` 已排好 |
| 截图里的字切掉一半 | 手机从上沿探下来，下边停在一整行的后面 |
| 大字压在花的画面上看不清 | 画面用渐变遮罩淡出去，字放在干净的地方 |
| 草稿里图片不显示，`mask-image` 没反应 | 本地打开网页时用不了图片遮罩：先把图处理成透明 PNG；渐变遮罩可以用 |
| Logo 发虚或偏小 | 有的 SVG 自带留白，换裁好边的版本 |
| 整组看着像一张图换了颜色 | 底色换了版式没换：物件特写、满版结构、竖排大字、界面、数据，各来一种 |
