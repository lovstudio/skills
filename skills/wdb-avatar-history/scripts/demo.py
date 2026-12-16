#!/usr/bin/env python3
"""造一个假账号：头像是画出来的，群头像是拼出来的，答案已知。自测和示例图都用它，不含任何真人数据。

  python3 demo.py --out demo-wall.jpg     用假账号走一遍完整流程，出一张示例总览图
"""
import argparse
import datetime
import io
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import avatar_history as history  # noqa: E402
from avatar_history import Image, ImageDraw, np  # noqa: E402

S = 264   # 先画大一倍，缩小后边缘就平滑了
ME = "owner"


def gradient(top, bottom):
    ramp = np.linspace(0, 1, S)[:, None, None]
    pixels = np.array(top) * (1 - ramp) + np.array(bottom) * ramp
    return Image.fromarray(np.repeat(pixels, S, axis=1).astype(np.uint8))


def sea(d):
    d.ellipse((92, 78, 172, 158), fill=(255, 226, 160))
    d.rectangle((0, 150, S, S), fill=(36, 84, 120))
    for i in range(6):
        d.line((132 - 46 + i * 5, 166 + i * 15, 132 + 46 - i * 5, 166 + i * 15), fill=(250, 190, 130), width=5)


def mountains(d):
    d.ellipse((176, 36, 218, 78), fill=(250, 246, 230))
    d.polygon([(-30, S), (86, 92), (190, S)], fill=(70, 104, 112))
    d.polygon([(86, 92), (62, 128), (84, 120), (98, 136), (112, 126)], fill=(240, 244, 244))
    d.polygon([(90, S), (196, 126), (310, S)], fill=(44, 72, 84))


def cat(d):
    for ear in ([(62, 110), (70, 44), (122, 82)], [(202, 110), (194, 44), (142, 82)]):
        d.polygon(ear, fill=(52, 46, 48))
    d.ellipse((54, 70, 210, 224), fill=(52, 46, 48))
    for x in (98, 166):
        d.ellipse((x - 20, 120, x + 20, 160), fill=(244, 206, 84))
        d.ellipse((x - 6, 122, x + 6, 158), fill=(20, 18, 18))
    d.polygon([(124, 172), (140, 172), (132, 184)], fill=(232, 150, 150))


def plant(d):
    for box, turn in (((60, 60, 130, 150), 0), ((134, 60, 204, 150), 0), ((100, 24, 164, 130), 0)):
        d.ellipse(box, fill=(62 + turn, 128, 84))
    d.line((132, 120, 132, 180), fill=(40, 92, 60), width=6)
    d.polygon([(82, 170), (182, 170), (168, 244), (96, 244)], fill=(206, 112, 74))
    d.rectangle((76, 160, 188, 178), fill=(188, 94, 60))


def coffee(d):
    d.ellipse((38, 196, 226, 232), fill=(120, 92, 78))
    d.arc((168, 124, 224, 186), 270, 90, fill=(250, 246, 240), width=14)
    d.pieslice((56, 40, 190, 222), 0, 180, fill=(250, 246, 240))
    d.ellipse((56, 116, 190, 148), fill=(92, 58, 40))
    for x in (96, 124, 152):
        d.arc((x - 12, 50, x + 12, 100), 90, 270, fill=(255, 255, 255), width=6)


def house(d):
    for x, y in ((40, 40), (84, 70), (200, 34), (228, 84), (150, 26)):
        d.ellipse((x, y, x + 6, y + 6), fill=(255, 248, 220))
    d.polygon([(40, 140), (132, 70), (224, 140)], fill=(150, 66, 62))
    d.rectangle((62, 140, 202, 250), fill=(226, 206, 180))
    d.rectangle((84, 164, 122, 200), fill=(255, 214, 110))
    d.rectangle((144, 164, 182, 250), fill=(96, 68, 60))


def balloon(d):
    d.ellipse((66, 24, 198, 168), fill=(226, 84, 74))
    d.ellipse((96, 24, 168, 168), fill=(250, 214, 120))
    d.ellipse((120, 24, 144, 168), fill=(226, 84, 74))
    d.line((92, 146, 114, 206), fill=(110, 80, 60), width=4)
    d.line((172, 146, 150, 206), fill=(110, 80, 60), width=4)
    d.rectangle((110, 204, 154, 238), fill=(140, 96, 64))


def fish(d):
    d.polygon([(190, 132), (246, 82), (246, 182)], fill=(246, 150, 60))
    d.ellipse((34, 78, 208, 186), fill=(250, 170, 70))
    d.ellipse((66, 108, 94, 136), fill=(255, 255, 255))
    d.ellipse((74, 114, 90, 130), fill=(20, 20, 30))
    d.arc((96, 84, 150, 180), 280, 80, fill=(255, 238, 210), width=12)
    for x, y, r in ((22, 60, 10), (44, 34, 7), (14, 28, 5)):
        d.ellipse((x - r, y - r, x + r, y + r), outline=(255, 255, 255), width=4)


def bicycle(d):
    for x in (74, 190):
        d.ellipse((x - 48, 124, x + 48, 220), outline=(30, 34, 40), width=8)
    for line in ((74, 172, 112, 98), (112, 98, 176, 98), (176, 98, 132, 172), (132, 172, 112, 98), (132, 172, 74, 172), (176, 98, 190, 172), (176, 98, 172, 70)):
        d.line(line, fill=(214, 70, 60), width=8)
    d.line((94, 88, 128, 88), fill=(30, 34, 40), width=12)
    d.line((156, 68, 192, 72), fill=(30, 34, 40), width=8)


def tree(d):
    d.ellipse((-60, 178, 324, 400), fill=(96, 150, 84))
    d.rectangle((122, 130, 142, 214), fill=(96, 66, 48))
    for box in ((72, 60, 152, 140), (112, 60, 192, 140), (92, 26, 172, 106)):
        d.ellipse(box, fill=(232, 130, 150))


def penguin(d):
    d.ellipse((62, 30, 202, 250), fill=(36, 40, 54))
    d.ellipse((86, 92, 178, 244), fill=(246, 246, 244))
    for x in (106, 158):
        d.ellipse((x - 15, 66, x + 15, 98), fill=(255, 255, 255))
        d.ellipse((x - 6, 76, x + 6, 90), fill=(10, 10, 14))
    d.polygon([(118, 100), (146, 100), (132, 120)], fill=(246, 170, 50))


def record(d):
    for r, colour in ((112, (28, 28, 32)), (84, (48, 48, 54)), (80, (28, 28, 32)), (60, (48, 48, 54)), (56, (28, 28, 32)), (40, (222, 92, 70)), (8, (250, 244, 236))):
        d.ellipse((132 - r, 132 - r, 132 + r, 132 + r), fill=colour)


def umbrella(d):
    for x in range(10, S, 34):
        for y in range(14, S, 52):
            d.line((x, y, x - 8, y + 22), fill=(176, 200, 220), width=4)
    d.pieslice((36, 50, 228, 242), 180, 360, fill=(246, 196, 60))
    d.line((132, 146, 132, 222), fill=(70, 56, 50), width=8)
    d.arc((96, 198, 136, 242), 0, 180, fill=(70, 56, 50), width=8)


def cactus(d):
    d.rectangle((0, 206, S, S), fill=(222, 178, 120))
    d.rounded_rectangle((108, 60, 156, 220), 24, fill=(58, 124, 96))
    d.rounded_rectangle((60, 110, 88, 168), 14, fill=(58, 124, 96))
    d.rectangle((74, 146, 120, 168), fill=(58, 124, 96))
    d.rounded_rectangle((176, 90, 204, 150), 14, fill=(58, 124, 96))
    d.rectangle((146, 130, 190, 150), fill=(58, 124, 96))
    d.ellipse((118, 44, 146, 70), fill=(236, 110, 140))


# 从新到旧：（哪天开始用, 画什么, 背景从上到下的颜色）
LOOKS = (
    ("2026-10-12", sea, ((246, 160, 110), (252, 214, 170))),
    ("2026-06-03", cat, ((250, 224, 206), (244, 200, 180))),
    ("2026-01-18", record, ((240, 200, 90), (232, 180, 70))),
    ("2025-08-30", bicycle, ((206, 228, 224), (236, 240, 226))),
    ("2025-02-09", mountains, ((150, 170, 210), (226, 206, 212))),
    ("2024-09-21", plant, ((244, 236, 218), (232, 222, 200))),
    ("2024-04-14", fish, ((70, 150, 190), (30, 92, 140))),
    ("2023-10-05", penguin, ((170, 214, 236), (222, 240, 248))),
    ("2023-02-11", house, ((26, 34, 70), (70, 64, 110))),
    ("2022-03-20", umbrella, ((92, 116, 150), (126, 146, 172))),
    ("2021-07-02", balloon, ((120, 188, 230), (220, 238, 246))),
    ("2020-11-15", coffee, ((176, 130, 110), (146, 104, 88))),
    ("2020-02-01", cactus, ((252, 226, 180), (248, 200, 150))),
    ("2019-03-08", tree, ((206, 224, 240), (246, 238, 226))),
)


def portrait_of(look):
    _, motif, sky = look
    image = gradient(*sky)
    motif(ImageDraw.Draw(image))
    return image.resize((132, 132), Image.LANCZOS)


def stranger(rng):
    """别人的头像：随机的色块，互不相同就行。"""
    colour = [tuple(rng.randrange(30, 235) for _ in range(3)) for _ in range(4)]
    image = Image.new("RGB", (S, S), colour[0])
    d = ImageDraw.Draw(image)
    for c in colour[1:]:
        x, y, w, h = rng.randrange(-40, 180), rng.randrange(-40, 180), rng.randrange(80, 220), rng.randrange(80, 220)
        (d.ellipse if rng.random() < 0.5 else d.rectangle)((x, y, x + w, y + h), fill=c)
    return image.resize((132, 132), Image.LANCZOS)


def compose(faces, size):
    """按微信的排布把头像拼成群头像。"""
    icon = Image.new("RGB", (size, size), history.GRID_BACKGROUND)
    for face, (x0, y0, x1, y1) in zip(faces, history.BOXES[size][len(faces)]):
        side = x1 - x0
        radius = 0 if size == 139 else 6 if side > 50 else 4
        mask = Image.new("L", (side * 4, side * 4), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, side * 4 - 1, side * 4 - 1), radius * 4, fill=255)
        icon.paste(face.resize((side, side), Image.LANCZOS), (x0, y0), mask.resize((side, side), Image.LANCZOS))
    return jpeg(icon)


def jpeg(image, quality=82):
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()


def stamp(day):
    return history.utc(day) + 12 * 3600


class DemoSource:
    """和 WeChatSource 同样的接口。"""

    def __init__(self, seed=20261207, groups=420, swaps=4, dead=12):
        rng = random.Random(seed)
        self.looks = [(stamp(look[0]), portrait_of(look)) for look in reversed(LOOKS)]   # 从旧到新
        people = ["friend%03d" % i for i in range(160)]
        self.faces = {name: stranger(rng) for name in people}
        self.rooms, self.icons, self.cache = [], {}, {}
        start, end = stamp(LOOKS[-1][0]), stamp("2026-12-01")
        times = sorted(rng.randrange(start, end) for _ in range(groups))
        times += [t + 3 * 3600 for t, _ in self.looks]                      # 每换一次头像，当天都有群头像重拼
        times += [t + 2 * history.DAY + 600 * i for t, _ in self.looks for i in range(2)]
        for n, composed in enumerate(sorted(times)):
            room = "group%04d" % n
            others = rng.sample(people, rng.choice((1, 2, 3, 4, 5, 6, 7, 8, 8, 8)))
            members = others[:]
            members.insert(rng.randrange(len(members) + 1), ME)
            faces = [self.face_at(composed) if m == ME else self.faces[m] for m in members]
            data = compose(faces, rng.choice((139, 139, 144)))
            url = "demo://%s" % room
            # 早年的群头像被搬过家，服务器日期不是当年的
            shown = composed if composed > stamp("2022-12-20") else rng.choice((stamp("2023-08-02"), stamp("2024-03-21"))) + rng.randrange(history.DAY)
            if n % max(1, len(times) // max(1, dead)) == 5:
                self.cache[room] = data                                       # 地址失效，本机缓存里还有
            else:
                self.icons[url] = (data, shown)
            self.rooms.append({"room": room, "members": members, "count": len(members), "cid": 5000 + n * 3, "url": url,
                               "announced": composed - rng.randrange(1, 20) * history.DAY if rng.random() < 0.3 else None})
        for n in range(swaps):   # 名单顺序和九宫格对不上的群：切出来的是别人
            others = rng.sample(people, 4)
            data = compose([self.faces[m] for m in others[1:]] + [self.face_at(end)], 139)
            url = "demo://swap%d" % n
            self.icons[url] = (data, stamp("2025-05-05") + n * 3600)
            self.rooms.append({"room": "swap%d" % n, "members": [ME] + others[1:], "count": 4, "cid": 200000 + n * 500, "url": url, "announced": None})
        self.rooms.append({"room": "far", "members": people[:9], "count": 40, "cid": 300000, "url": "", "announced": None})   # 本人排在 9 位之后

    def face_at(self, when):
        return [face for start, face in self.looks if start <= when][-1]

    def load(self):
        return {"me": ME, "groups": self.rooms}

    def download(self, url):
        data, when = self.icons.get(url, (None, None))
        return data, when, "ok" if data else "expired"

    def cached(self, names):
        known = dict(self.cache, **{n: jpeg(self.faces[n]) for n in names if n in self.faces})
        return {n: known[n] for n in names if n in known}

    def own_avatar(self, me):
        return jpeg(self.looks[-1][1], 92)


def main():
    parser = argparse.ArgumentParser(description="用假账号走一遍完整流程，出一张示例总览图")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        work = history.open_work(os.path.join(folder, "work"), create=True)
        summary = history.recover(DemoSource(), work)
        history.make_wall(work, args.out)
    return history.emit(dict({"ok": True, "planted": len(LOOKS), "from": LOOKS[-1][0], "madeOn": datetime.date.today().isoformat()}, **summary))


if __name__ == "__main__":
    sys.exit(main())
