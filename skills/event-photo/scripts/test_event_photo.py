#!/usr/bin/env python3
"""离线测试：全部用合成图，不含真人照片。 python3 scripts/test_event_photo.py"""
import csv
import hashlib
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import event_photo as ep  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

# 三种深浅的皮肤色；人脸框和五个点按正脸比例给，绕开检测器
SKINS = [(232, 196, 172), (178, 128, 98), (104, 70, 52)]


def face_row(x, y, w):
    h = w * 1.25
    pts = [(.3, .4), (.7, .4), (.5, .58), (.35, .78), (.65, .78)]
    return [x, y, w, h] + [v for px, py in pts for v in (x + px * w, y + py * h)] + [0.95]


def scene(W, H, seed=0, people=True):
    rng = np.random.default_rng(seed)
    im = Image.new("RGB", (W, H), (96, 104, 112))
    d = ImageDraw.Draw(im)
    for _ in range(40):
        x, y = rng.integers(0, W), rng.integers(0, H)
        d.rectangle([int(x), int(y), int(x + W // 8), int(y + H // 10)], fill=tuple(int(v) for v in rng.integers(40, 220, 3)))
    faces = []
    if people:
        w = int(min(W, H) * 0.18)
        for k, color in enumerate(SKINS):
            x, y = int(W * (0.12 + 0.27 * k)), int(H * 0.5)
            d.ellipse([x - w * .1, y - w * .2, x + w * 1.1, y + w * 1.45], fill=color)
            faces.append(face_row(x, y, w))
    px = np.asarray(im).astype(np.int16) + rng.normal(0, 5, (H, W, 1)).astype(np.int16)
    return Image.fromarray(np.clip(px, 0, 255).astype(np.uint8)), faces


def make_logo(path):
    im = Image.new("RGBA", (1200, 260), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([40, 30, 240, 230], fill=(220, 90, 40, 255))
    d.rounded_rectangle([280, 50, 1160, 210], 24, fill=(220, 90, 40, 255))
    d.rectangle([340, 100, 1100, 160], fill=(255, 255, 255, 255))
    im.save(path)


def pixels(path):
    with Image.open(path) as im:
        return np.array(im.convert("RGB"))


def call(*args):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ep.main([str(a) for a in args])
    return code, out.getvalue() + err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.src, self.work, self.logo = self.tmp / "src", self.tmp / "work", self.tmp / "logo.png"
        self.src.mkdir()
        make_logo(self.logo)

    def tearDown(self):
        self._tmp.cleanup()

    def scan(self, faces=None):
        code, text = call("scan", self.src, "--work", self.work, "--logo", self.logo, "--prefix", "活动", "-j", 2)
        self.assertEqual(code, 0, text)
        p = self.work / "scan.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        for row in data["photos"]:
            if faces and row["file"] in faces:
                row["faces"] = faces[row["file"]]
        p.write_text(json.dumps(data), encoding="utf-8")
        return text

    def config(self, **kw):
        p = self.work / "config.json"
        cfg = json.loads(p.read_text(encoding="utf-8"))
        for k, v in kw.items():
            cfg[k] = {**cfg["logo"], **v} if k == "logo" else v
        p.write_text(json.dumps(cfg), encoding="utf-8")

    def run_all(self, name="out", code=0):
        got, text = call("run", "--work", self.work, "--out", self.tmp / name, "-j", 2)
        self.assertEqual(got, code, text)
        with open(self.tmp / name / ep.MANIFEST, newline="", encoding="utf-8-sig") as fh:
            return {r["原图"]: r for r in csv.DictReader(fh)}

    def verify(self, name="out"):
        return call("verify", "--work", self.work, "--out", self.tmp / name, "-j", 2)


class Batch(Base):
    def test_bad_files_do_not_stop_the_batch(self):
        scene(900, 600)[0].save(self.src / "good.jpg")
        data = (self.src / "good.jpg").read_bytes()
        (self.src / "cut.jpg").write_bytes(data[:len(data) // 3])
        (self.src / "text.jpg").write_text("not a photo")
        (self.src / "zero.jpg").touch()
        for o in (0, 2, 3, 4, 5, 6, 7, 8, 9):
            ex = Image.Exif()
            ex[0x0112] = o
            scene(900, 600)[0].save(self.src / f"orient{o}.jpg", exif=ex.tobytes())
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.src.iterdir()}
        self.scan()
        rows = self.run_all(code=3)
        self.assertEqual({n for n, r in rows.items() if r["状态"] == "失败"}, {"cut.jpg", "text.jpg", "zero.jpg"})
        self.assertTrue(all(r["说明"] for r in rows.values() if r["状态"] == "失败"))
        for o in (0, 2, 3, 4, 9):
            self.assertEqual((rows[f"orient{o}.jpg"]["宽"], rows[f"orient{o}.jpg"]["高"]), ("900", "600"))
        for o in (5, 6, 7, 8):
            self.assertEqual((rows[f"orient{o}.jpg"]["宽"], rows[f"orient{o}.jpg"]["高"]), ("600", "900"))
        self.assertEqual(before, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.src.iterdir()})
        self.assertEqual(self.verify()[0], 0)

    def test_private_exif_removed_and_credit_kept(self):
        ex = Image.Exif()
        ex[0x010F], ex[0x013B] = "TestCam", "Photographer"
        ex[0x8825] = {1: "N", 2: (39.0, 54.0, 0.0)}
        ex[0x8769] = {0xA431: "SERIAL123", 0xA430: "OWNER", 0x9003: "2026:01:02 03:04:05"}
        scene(900, 600)[0].save(self.src / "a.jpg", exif=ex.tobytes())
        self.scan()
        self.run_all()
        path = next((self.tmp / "out").glob("*.jpg"))
        self.assertNotIn(b"SERIAL123", path.read_bytes())
        self.assertNotIn(b"OWNER", path.read_bytes())
        with Image.open(path) as im:
            got = im.getexif()
            taken = got.get_ifd(0x8769)[0x9003]
        self.assertNotIn(0x8825, got)
        self.assertEqual((got[0x010F], got[0x013B]), ("TestCam", "Photographer"))
        self.assertEqual(taken, "2026:01:02 03:04:05")

    def test_refuses_to_overwrite_or_touch_source(self):
        scene(900, 600)[0].save(self.src / "a.jpg")
        self.assertEqual(call("scan", self.src, "--work", self.src / "w")[0], 2)
        self.scan()
        self.assertEqual(call("run", "--work", self.work, "--out", self.src / "o")[0], 2)
        self.run_all()
        self.assertEqual(call("run", "--work", self.work, "--out", self.tmp / "out")[0], 2)
        scene(900, 600, 1)[0].save(self.src / "b.jpg")
        code, text = call("run", "--work", self.work, "--out", self.tmp / "out2")
        self.assertEqual(code, 2)
        self.assertIn("重新 scan", text)

    def test_wechat_names_keep_their_numbers(self):
        for n in (7, 12):
            scene(600, 400)[0].save(self.src / f"微信图片_20260101120000_{n}_29.jpg")
        self.scan()
        self.run_all()
        self.assertEqual({p.name for p in (self.tmp / "out").glob("*.jpg")}, {"活动-007.jpg", "活动-012.jpg"})

    def test_sample_picks_landscape_and_portrait(self):
        for n in range(4):
            scene(900, 600, n)[0].save(self.src / f"l{n}.jpg")
            scene(600, 900, n)[0].save(self.src / f"p{n}.jpg")
        self.scan()
        code, text = call("sample", "--work", self.work, "-j", 2)
        self.assertEqual(code, 0, text)
        sizes = [pixels(p).shape[1::-1] for p in (self.work / "sample").glob("*.jpg")]
        self.assertEqual(len(sizes), 3)
        self.assertEqual({w > h for w, h in sizes}, {True, False})


class Logo(Base):
    SIZES = [(1067, 1600), (1600, 1067), (4000, 2666), (2336, 3504), (1200, 1200)]

    def make(self):
        for n, (w, h) in enumerate(self.SIZES):
            scene(w, h, n, people=False)[0].save(self.src / f"{n}.jpg", quality=92)
        self.scan()

    def test_same_place_and_size_in_every_photo_and_corner(self):
        self.make()
        for corner in sorted(ep.CORNERS):
            self.config(logo={"corner": corner})
            self.run_all(corner)
            code, text = self.verify(corner)
            self.assertEqual(code, 0, text)
            self.assertIn("5/5", text)

    def test_verify_catches_moved_resized_and_missing_logo(self):
        self.make()
        for name, change in (("moved", {"margin": 0.043}), ("resized", {"width": 0.265}), ("missing", {"file": None})):
            self.config(logo={"file": str(self.logo), "margin": 0.04, "width": 0.26, **change})
            self.run_all(name)
            self.config(logo={"file": str(self.logo), "margin": 0.04, "width": 0.26})
            code, text = self.verify(name)
            self.assertEqual(code, 1, f"{name}\n{text}")
            self.assertEqual(text.count("不合格"), 5, f"{name}\n{text}")

    def test_one_rule_for_the_whole_set(self):
        self.make()
        self.config(photos={"001": {"corner": "top-left"}})
        code, text = call("run", "--work", self.work, "--out", self.tmp / "x")
        self.assertEqual(code, 2)
        self.assertIn("全组只有一套规则", text)

    def test_square_logo_is_not_huge(self):
        sq = np.zeros((500, 500, 4), np.uint8)
        self.assertEqual(ep.logo_box(1000, 800, sq, {})[2], 90)
        self.assertEqual(ep.logo_box(1000, 800, np.zeros((100, 500, 4), np.uint8), {})[2], 260)

    def test_opaque_logo_needs_confirmation(self):
        scene(900, 600)[0].save(self.src / "a.jpg")
        Image.new("RGB", (400, 100), "white").save(self.logo)
        self.scan()
        code, text = call("run", "--work", self.work, "--out", self.tmp / "o")
        self.assertEqual(code, 2)
        self.assertIn("透明底", text)


class Skin(Base):
    def test_people_keep_their_own_skin_tone(self):
        for tint in ((1, 1, 1), (1.15, .88, 1.12), (.85, .95, 1.2)):
            im, faces = scene(1800, 1200)
            px = np.clip(np.asarray(im) * np.array(tint), 0, 255).astype(np.uint8)
            lab = ep.to_lab(px)
            before = np.array([ep.skin_median(lab, f) for f in faces])
            ep.expose(lab, faces, 0)
            shift = ep.cast(lab, faces)
            for f in faces:
                ep.retouch(lab, f, 1.0, shift)
            after = np.array([ep.skin_median(lab, f) for f in faces])
            self.assertTrue(before[0, 0] > before[1, 0] > before[2, 0])
            gap_b, gap_a = before[:-1, 0] - before[1:, 0], after[:-1, 0] - after[1:, 0]
            self.assertTrue((gap_a > gap_b * 0.8).all(), f"{tint} {gap_b} -> {gap_a}")
            self.assertTrue((after[:, 0] > before[:, 0] - 3).all(), f"不许把人压暗 {tint}")

    def test_every_face_is_retouched_unless_excluded(self):
        im, faces = scene(1800, 1200)
        d, rng = ImageDraw.Draw(im), np.random.default_rng(3)
        for f, color in zip(faces, SKINS):  # 给每张脸加斑，修没修一看便知
            for _ in range(60):
                x, y = f[0] + f[2] * rng.uniform(.15, .85), f[1] + f[3] * rng.uniform(.5, .72)
                d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(color[0], color[1] - 12, color[2] - 10))
        im.save(self.src / "a.png")
        self.scan({"a.png": faces})
        self.config(tone=False, photos={"001": {"skip_faces": [2]}}, logo={"file": None})
        rows = self.run_all("skip")
        self.assertEqual((rows["a.png"]["修了"], rows["a.png"]["排除"]), ("2", "1"))
        self.config(photos={"001": {"strength": 0}})
        self.run_all("none")
        a, b = (pixels(next((self.tmp / n).glob("*.jpg"))).astype(int) for n in ("skip", "none"))

        def change(f):
            x, y, w, h = (int(v) for v in f[:4])
            return float(np.abs(a[y + h // 2:y + h * 7 // 10, x + w // 5:x + w * 4 // 5] - b[y + h // 2:y + h * 7 // 10, x + w // 5:x + w * 4 // 5]).mean())
        d = [change(f) for f in faces]
        self.assertLess(d[1], 0.2, d)  # 排除的脸：和完全不美颜一样
        self.assertGreater(min(d[0], d[2]), 0.8, d)

    def test_cast_is_one_shift_and_leaves_normal_and_mono_alone(self):
        im, faces = scene(1800, 1200)
        self.assertEqual(ep.cast(ep.to_lab(np.asarray(im)), faces), (0.0, 0.0))
        grey = np.repeat(np.asarray(im.convert("L"))[..., None], 3, 2)
        self.assertEqual(ep.cast(ep.to_lab(grey), faces), (0.0, 0.0))
        pink = np.clip(np.asarray(im) * np.array((1.15, .8, 1.2)), 0, 255).astype(np.uint8)
        a, b = ep.cast(ep.to_lab(pink), faces)
        self.assertLess(a, 0)
        self.assertGreater(b, 0)
        self.assertLessEqual(max(abs(a), abs(b)), 4)

    def test_already_edited_photos_are_not_graded_again(self):
        ex = Image.Exif()
        ex[0x0131] = "Adobe Photoshop Lightroom"
        scene(900, 600)[0].save(self.src / "a.jpg", exif=ex.tobytes())
        scene(900, 600, 1)[0].save(self.src / "b.jpg")
        self.scan()
        rows = self.run_all()
        self.assertEqual((rows["a.jpg"]["调色"], rows["b.jpg"]["调色"]), ("否", "是"))


if __name__ == "__main__":
    unittest.main()
