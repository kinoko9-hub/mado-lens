"""
小窓翻訳ツール（重ね表示版）Mac用

使い方:
  1. 操作パネルの「範囲を選ぶ」を押す
  2. 画面上の英語をマウスでドラッグして囲む（やめるときは esc キー）
  3. 英文があった場所ごとに、日本語訳の札が重なって表示される（翻訳レンズ風）
     - 数秒ごとに読み取り直し、文字が変わったときだけ訳し直す
     - 訳はクリックをすり抜けるので、下のボタンはそのまま押せる

翻訳エンジン（ENGINE で選ぶ。"auto" なら上から順に使えるものを使う）:
  - "apple": Mac標準の翻訳（同じフォルダに apple_translate があれば。無料・無制限）
  - "deepl": DeepL（環境変数 DEEPL_AUTH_KEY か、同じフォルダの deepl_key.txt にキー）
  - "argos": Argos Translate（PCの中だけで翻訳。完全無料）
"""

import atexit
import difflib
import json
import os
import queue
import re
import select
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

import Quartz
from AppKit import NSApplication
from Foundation import NSURL
from ocrmac import ocrmac
from PIL import Image, ImageFilter

try:
    from PIL import ImageTk  # ぼかした背景をTkに表示するため
except Exception:
    ImageTk = None

INTERVAL_SEC = 0.5          # 何秒ごとに読み取り直すか（重いと感じたら 1.0〜2.0 に）
OVERLAY_STYLE = "blend"     # 訳の見せ方:
                            #   "blend" … 元の文字をぼかして消し、元の色で訳を書く（なじむ）
                            #   "solid" … 元の背景色で塗りつぶし、元の文字色で訳を書く
                            #   "dark"  … 黒い札に白文字（以前の表示）
OVERLAY_ALPHA = 0.88        # "dark" のときの札の濃さ（0〜1）
FONT_MAX, FONT_MIN = 20, 8  # 訳の文字サイズ（元の範囲に収まるように自動で縮める）
PARAGRAPH_GAP = 0.3         # 行と行のすき間が「行の高さ × これ」より広ければ別の段落として訳す
SHOT_PATH = os.path.join(tempfile.gettempdir(), "mado_honyaku.png")
OVERLAY_TITLE = "mado_overlay"
ENGINE = "auto"             # "auto" / "apple" / "deepl" / "argos"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
APPLE_HELPER = os.path.join(BASE_DIR, "apple_translate")


# ---------- DeepLキー ----------
def load_deepl_key():
    key = os.environ.get("DEEPL_AUTH_KEY")
    if key:
        return key.strip()
    key_file = os.path.join(BASE_DIR, "deepl_key.txt")
    if os.path.exists(key_file):
        with open(key_file, encoding="utf-8") as f:
            return f.read().strip() or None
    return None


DEEPL_KEY = load_deepl_key()


def pick_engine():
    if ENGINE != "auto":
        return ENGINE
    if os.path.exists(APPLE_HELPER):
        return "apple"
    if DEEPL_KEY:
        return "deepl"
    return "argos"


ACTIVE_ENGINE = pick_engine()
ENGINE_LABEL = {"apple": "Apple（Mac標準・無料）", "deepl": "DeepL", "argos": "Argos（オフライン）"}[ACTIVE_ENGINE]


# ---------- 1. 画面の範囲を撮る（自分の重ね表示より下だけ） ----------
def capture_below(window_number, x, y, w, h):
    """指定範囲を撮影する。重ね表示ウィンドウ自身は写さない。
    window_number は画面側（メインの流れ）で調べた重ね表示ウィンドウの番号。
    0 のときは重ね表示が今のデスクトップにないので、ふつうに撮る。"""
    rect = Quartz.CGRectMake(x, y, w, h)
    if window_number:
        option = Quartz.kCGWindowListOptionOnScreenBelowWindow
    else:
        option = Quartz.kCGWindowListOptionOnScreenOnly
    image = Quartz.CGWindowListCreateImage(
        rect, option, window_number or 0, Quartz.kCGWindowImageDefault
    )
    if image is None:
        raise RuntimeError("画面を撮れませんでした。画面収録の許可を確認してください。")
    url = NSURL.fileURLWithPath_(SHOT_PATH)
    dest = Quartz.CGImageDestinationCreateWithURL(url, "public.png", 1, None)
    Quartz.CGImageDestinationAddImage(dest, image, None)
    Quartz.CGImageDestinationFinalize(dest)
    return SHOT_PATH


# ---------- 2. 文字を読み取る ----------
def read_lines(path, width, height):
    """1行ずつ読み取り、範囲内での位置（左上基準、ポイント単位）も返す。"""
    results = ocrmac.OCR(path, language_preference=["en-US"]).recognize()
    lines = []
    for text, _conf, (bx, by, bw, bh) in results:
        text = text.strip()
        if not text:
            continue
        # Visionの座標は「左下が原点・0〜1」なので、「左上が原点・ポイント」に直す
        x = bx * width
        y = (1 - by - bh) * height
        lines.append({"text": text, "x": x, "y": y, "w": bw * width, "h": bh * height})
    return lines


def group_blocks(lines):
    """近くにある行を「ひとかたまりの文章」にまとめる。
    1行ずつ訳すと文が途中で切れて変な訳になるため、段落単位で訳す。"""
    blocks = []
    for ln in sorted(lines, key=lambda l: (l["y"], l["x"])):
        placed = False
        for b in blocks:
            last = b["lines"][-1]
            gap = ln["y"] - (last["y"] + last["h"])
            similar_height = 0.7 < ln["h"] / max(last["h"], 1) < 1.4
            # 行間がせまいときだけ同じ段落とみなす（段落の間のすき間では区切る）
            near_below = -0.5 * last["h"] < gap < PARAGRAPH_GAP * last["h"]
            # 左端がそろっている行だけをつなげる（見出しとボタンなどを混ぜない）
            same_left = abs(ln["x"] - b["x"]) < last["h"] * 1.0
            if similar_height and near_below and same_left:
                b["lines"].append(ln)
                right = max(b["x"] + b["w"], ln["x"] + ln["w"])
                bottom = ln["y"] + ln["h"]
                b["x"] = min(b["x"], ln["x"])
                b["w"] = right - b["x"]
                b["h"] = bottom - b["y"]
                placed = True
                break
        if not placed:
            blocks.append({"lines": [ln], "x": ln["x"], "y": ln["y"], "w": ln["w"], "h": ln["h"]})
    for b in blocks:
        b["text"] = " ".join(l["text"] for l in b["lines"])
        b["line_h"] = sum(l["h"] for l in b["lines"]) / len(b["lines"])
    return blocks


def layout_changed(prev, new):
    """前回表示したかたまりと比べて、文章や位置が変わったかを調べる。
    同じ文章のかたまりには前回の訳（"ja"）を引き継ぐので、訳し直しは新しい文章だけで済む。
    全体ではなくかたまりごとに比べるので、長い文章に1行増えただけでも気づける。"""
    changed = len(prev) != len(new)
    used = set()
    for b in new:
        match = None
        for i, p in enumerate(prev):
            if i not in used and is_same_text(b["text"], p["text"]):
                match = i
                break
        if match is None:
            changed = True
            continue
        used.add(match)
        p = prev[match]
        b["ja"] = p["ja"]
        if abs(b["x"] - p["x"]) > 3 or abs(b["y"] - p["y"]) > 3 or abs(b["h"] - p["h"]) > 4:
            changed = True  # 文章は同じでも場所が動いた（新しい行が上に足された など）
    return changed


def _distance(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def pick_colors(crop):
    """切り抜いた範囲から、背景色と文字色を推定する。
    背景色 … 縁の部分でいちばん多い色
    文字色 … 背景色からいちばん離れている色たちの平均"""
    w, h = crop.size
    px = crop.load()
    border = [px[x, 0] for x in range(w)] + [px[x, h - 1] for x in range(w)]
    border += [px[0, y] for y in range(h)] + [px[w - 1, y] for y in range(h)]
    buckets = {}
    for c in border:
        key = (c[0] // 24, c[1] // 24, c[2] // 24)
        buckets.setdefault(key, []).append(c)
    common = max(buckets.values(), key=len)
    bg = tuple(sum(c[i] for c in common) // len(common) for i in range(3))

    step = max(1, (w * h) // 20000)  # 大きい範囲は間引いて調べる
    pixels = list(crop.getdata())[::step]
    far = sorted(pixels, key=lambda c: _distance(c, bg), reverse=True)
    far = far[: max(1, len(far) // 60)]  # いちばん濃い（背景から遠い）部分だけ使う
    fg = tuple(sum(c[i] for c in far) // len(far) for i in range(3))
    if _distance(fg, bg) < 90:  # 差が小さいときは、背景の明るさで白か黒にする
        lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
        fg = (20, 20, 20) if lum > 140 else (240, 240, 240)
    return bg, fg


BLOCK_PAD = 2  # 元の文字より少しだけ広く覆う（ポイント）


def style_blocks(path, region_w, blocks):
    """かたまりごとに、元の画面から背景色・文字色・ぼかした背景を作る（裏側の流れで実行）。"""
    img = Image.open(path).convert("RGB")
    scale = img.width / max(region_w, 1)  # Retina では 1ポイント = 2ピクセル
    for b in blocks:
        left = max(int((b["x"] - BLOCK_PAD) * scale), 0)
        top = max(int((b["y"] - BLOCK_PAD) * scale), 0)
        right = min(int((b["x"] + b["w"] + BLOCK_PAD) * scale), img.width)
        bottom = min(int((b["y"] + b["h"] + BLOCK_PAD) * scale), img.height)
        if right - left < 2 or bottom - top < 2:
            b["bg"], b["fg"] = (0, 0, 0), (255, 255, 255)
            continue
        crop = img.crop((left, top, right, bottom))
        b["bg"], b["fg"] = pick_colors(crop)
        if OVERLAY_STYLE == "blend":
            size = (max(int(b["w"] + BLOCK_PAD * 2), 1), max(int(b["h"] + BLOCK_PAD * 2), 1))
            radius = max(3, b["line_h"] * 0.5)
            blurred = crop.resize(size).filter(ImageFilter.GaussianBlur(radius))
            # ぼかしただけだと元の文字の影が残るので、背景色を半分混ぜて薄める
            b["bg_img"] = Image.blend(blurred, Image.new("RGB", size, b["bg"]), 0.55)


def normalize(text):
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def is_same_text(a, b):
    """読み取りの小さな揺れは「同じ文章」とみなす（無駄な翻訳を減らす）。"""
    na, nb = normalize(a), normalize(b)
    if na == nb:
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() > 0.9


# ---------- 3. 翻訳する ----------
_cache = {}


def translate_many(texts):
    """複数のかたまりをまとめて訳す（訳したことがあるものは使い回す）。"""
    todo = [t for t in dict.fromkeys(texts) if normalize(t) not in _cache]
    if todo:
        if ACTIVE_ENGINE == "apple":
            results = _apple.translate(todo)
        elif ACTIVE_ENGINE == "deepl":
            results = translate_deepl(todo)
        else:
            results = [translate_offline(t) for t in todo]
        for t, r in zip(todo, results):
            _cache[normalize(t)] = r
    return [_cache[normalize(t)] for t in texts]


class AppleTranslator:
    """Swiftの補助プログラム（apple_translate）を起動したままにして、文章をやり取りする。"""

    def __init__(self):
        self.proc = None
        self.next_id = 0

    def _start(self):
        if not os.path.exists(APPLE_HELPER):
            raise RuntimeError("apple_translate が見つかりません。同じフォルダでビルドしてください。")
        self.proc = subprocess.Popen(
            [APPLE_HELPER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, bufsize=1,
        )
        msg = self._read(15)
        if not msg.get("ready"):
            raise RuntimeError("Apple翻訳の補助プログラムが起動できませんでした。")

    def _read(self, timeout):
        ready, _, _ = select.select([self.proc.stdout], [], [], timeout)
        if not ready:
            self.close()
            raise RuntimeError("Apple翻訳から応答がありません。翻訳言語（英語・日本語）を"
                               "ダウンロード済みか確認してください。")
        line = self.proc.stdout.readline()
        if not line:
            self.close()
            raise RuntimeError("Apple翻訳の補助プログラムが終了しました。")
        return json.loads(line)

    def translate(self, texts):
        if self.proc is None or self.proc.poll() is not None:
            self._start()
        self.next_id += 1
        self.proc.stdin.write(json.dumps({"id": self.next_id, "texts": texts}, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        msg = self._read(30)
        if "error" in msg:
            raise RuntimeError(f"Apple翻訳のエラー: {msg['error']}")
        return msg["results"]

    def close(self):
        if self.proc is not None:
            self.proc.kill()
            self.proc = None


_apple = AppleTranslator()
atexit.register(_apple.close)


def translate_deepl(texts):
    import json
    import urllib.error
    import urllib.request

    host = "api-free.deepl.com" if DEEPL_KEY.endswith(":fx") else "api.deepl.com"
    body = json.dumps({"text": texts, "target_lang": "JA"}).encode("utf-8")
    req = urllib.request.Request(
        f"https://{host}/v2/translate",
        data=body,
        headers={
            "Authorization": f"DeepL-Auth-Key {DEEPL_KEY}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            data = json.load(res)
    except urllib.error.HTTPError as e:
        if e.code == 403:
            raise RuntimeError("DeepLのキーが正しくないようです。deepl_key.txt を確認してください。")
        if e.code == 456:
            raise RuntimeError("DeepLで使える文字数を使い切りました。")
        raise RuntimeError(f"DeepLからエラーが返りました（{e.code}）")
    return [t["text"] for t in data["translations"]]


def translate_offline(text):
    import argostranslate.package
    import argostranslate.translate

    installed = argostranslate.translate.get_installed_languages()
    if not any(lang.code == "en" for lang in installed):
        argostranslate.package.update_package_index()
        pkg = next(
            p for p in argostranslate.package.get_available_packages()
            if p.from_code == "en" and p.to_code == "ja"
        )
        argostranslate.package.install_from_path(pkg.download())
    return argostranslate.translate.translate(text, "en", "ja")


# ---------- Macのウィンドウ設定 ----------
def find_nswindow(title):
    for win in NSApplication.sharedApplication().windows():
        if win.title() == title:
            return win
    return None


def pin_all_windows():
    """このアプリの全ウィンドウを、どのデスクトップ・全画面アプリの上にも出す。
    Tk が設定を戻してしまうことがあるので、1秒ごとに掛け直す。"""
    import AppKit
    count = 0
    for win in NSApplication.sharedApplication().windows():
        win.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces      # 全デスクトップに出る
            | AppKit.NSWindowCollectionBehaviorStationary          # 切り替えても動かない
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary # 全画面アプリの上にも出る
        )
        win.setLevel_(AppKit.NSStatusWindowLevel)  # ふつうのウィンドウより手前
        win.setHidesOnDeactivate_(False)
        count += 1
    return count


def become_accessory_app():
    """Dockに出ない「常駐ツール」扱いにする。全デスクトップ表示が効きやすくなる。"""
    import AppKit
    NSApplication.sharedApplication().setActivationPolicy_(
        AppKit.NSApplicationActivationPolicyAccessory
    )


def show_on_all_desktops(title, size=None):
    """指定ウィンドウを全デスクトップに出し、そのウィンドウを返す。"""
    pin_all_windows()
    win = find_nswindow(title)
    if win is None and size:
        # タイトルで見つからないときは大きさで探す
        w, h = size
        for cand in NSApplication.sharedApplication().windows():
            fr = cand.frame()
            if abs(fr.size.width - w) < 2 and abs(fr.size.height - h) < 2:
                win = cand
                break
    return win


# ---------- 範囲選択の画面 ----------
class RegionSelector:
    """画面全体にうっすら膜を張り、ドラッグで範囲を選ぶ。"""

    def __init__(self, root, on_done):
        self.on_done = on_done
        self.top = tk.Toplevel(root)
        self.top.title("mado_selector")
        self.top.overrideredirect(True)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.top.geometry(f"{sw}x{sh}+0+0")
        self.top.attributes("-topmost", True)
        self.top.attributes("-alpha", 0.25)
        self.canvas = tk.Canvas(self.top, bg="gray20", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_text(
            sw // 2, 60, text="訳したい範囲をドラッグで囲んでください（esc でキャンセル）",
            fill="white", font=("Hiragino Sans", 22),
        )
        self.start = None
        self.rect = None
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.top.bind("<Escape>", lambda e: self.finish(None))
        self.top.update()
        show_on_all_desktops("mado_selector")
        self.top.focus_force()

    def press(self, e):
        self.start = (e.x_root, e.y_root)
        self.rect = self.canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=3)

    def drag(self, e):
        if self.rect:
            x0, y0 = self.start
            ox, oy = self.top.winfo_rootx(), self.top.winfo_rooty()
            self.canvas.coords(self.rect, x0 - ox, y0 - oy, e.x, e.y)

    def release(self, e):
        if not self.start:
            return
        x0, y0 = self.start
        x, y = min(x0, e.x_root), min(y0, e.y_root)
        w, h = abs(e.x_root - x0), abs(e.y_root - y0)
        self.finish((x, y, w, h) if w > 10 and h > 10 else None)

    def finish(self, region):
        self.top.destroy()
        self.on_done(region)


# ---------- 訳を重ねて表示するウィンドウ ----------
class Overlay:
    def __init__(self, root, region):
        x, y, w, h = region
        self.w, self.h = w, h
        self.top = tk.Toplevel(root)
        self.top.title(OVERLAY_TITLE)
        self.top.overrideredirect(True)
        self.top.geometry(f"{w}x{h}+{x}+{y}")
        self.top.attributes("-topmost", True)
        self.top.attributes("-alpha", OVERLAY_ALPHA if OVERLAY_STYLE == "dark" else 1.0)
        # 背景を透明にして、訳の札だけが見えるようにする
        try:
            self.top.attributes("-transparent", True)
            self.top.configure(bg="systemTransparent")
        except tk.TclError:
            self.top.configure(bg="black")
        self.labels = []
        self.top.update()

        self.nswin = show_on_all_desktops(OVERLAY_TITLE, size=(w, h))
        if self.nswin is not None:
            self.nswin.setIgnoresMouseEvents_(True)  # クリックを下にすり抜けさせる

    def set_blocks(self, blocks):
        """かたまりごとに、元の英文の位置へ訳を置く。"""
        for lb in self.labels:
            lb.destroy()
        self.labels = []
        if OVERLAY_STYLE == "dark":
            self._set_dark(blocks)
            return
        for b in blocks:
            self.labels.append(self._make_blended(b))

    def _make_blended(self, b):
        """元の文字を覆い（ぼかし or 背景色）、元の文字色で訳を書く。
        訳は元の英文の範囲の中で折り返し、収まる大きさまで文字を縮める。"""
        bx = max(int(b["x"] - BLOCK_PAD), 0)
        by = max(int(b["y"] - BLOCK_PAD), 0)
        bw = max(int(b["w"] + BLOCK_PAD * 2), 20)
        bh = max(int(b["h"] + BLOCK_PAD * 2), 10)
        bg = "#%02x%02x%02x" % b.get("bg", (0, 0, 0))
        fg = "#%02x%02x%02x" % b.get("fg", (255, 255, 255))

        cv = tk.Canvas(self.top, width=bw, height=bh, bg=bg, highlightthickness=0, bd=0)
        if OVERLAY_STYLE == "blend" and ImageTk is not None and b.get("bg_img") is not None:
            photo = ImageTk.PhotoImage(b["bg_img"])
            cv.create_image(0, 0, anchor="nw", image=photo)
            cv.photo = photo  # 画像が消えないように持たせておく

        start = int(min(FONT_MAX, max(FONT_MIN, b["line_h"] * 0.75)))
        font = tkfont.Font(family="Hiragino Sans", size=start)
        cv.font = font
        text_id = cv.create_text(BLOCK_PAD, 0, anchor="nw", text=b["ja"], fill=fg,
                                 font=font, width=bw - BLOCK_PAD * 2)
        for size in range(start, FONT_MIN - 1, -1):
            font.configure(size=size)
            cv.update_idletasks()
            x0, y0, x1, y1 = cv.bbox(text_id)
            if y1 - y0 <= bh:
                break
        else:
            cv.config(height=y1 - y0 + 2)  # どうしても収まらないときだけ少し伸ばす
        cv.place(x=bx, y=by)
        return cv

    def _set_dark(self, blocks):
        """以前の表示（黒い札に白文字）。"""
        for b in blocks:
            width = max(int(b["w"]) + 6, 40)
            # 元の文字の高さに近い大きさから始めて、収まるまで縮める
            start = int(min(FONT_MAX, max(FONT_MIN, b["line_h"] * 0.8)))
            font = tkfont.Font(family="Hiragino Sans", size=start)
            lb = tk.Label(
                self.top, text=b["ja"], fg="white", bg="black", font=font,
                justify="left", anchor="nw", wraplength=width, padx=3, pady=1,
            )
            lb.font = font  # フォントが消えないように持たせておく
            lb.place(x=max(int(b["x"]) - 3, 0), y=max(int(b["y"]) - 1, 0))
            limit = b["h"] + b["line_h"] * 0.6
            for size in range(start, FONT_MIN - 1, -1):
                font.configure(size=size)
                lb.update_idletasks()
                if lb.winfo_reqheight() <= limit:
                    break
            self.labels.append(lb)

    def destroy(self):
        self.top.destroy()


# ---------- 操作パネル ----------
class App:
    def __init__(self, root):
        self.root = root
        root.title("小窓翻訳")
        root.geometry("300x150+40+40")
        root.attributes("-topmost", True)

        row = tk.Frame(root)
        row.pack(fill="x", padx=8, pady=8)
        tk.Button(row, text="範囲を選ぶ", command=self.select).pack(side="left", expand=True, fill="x")
        self.pause_btn = tk.Button(row, text="一時停止", command=self.toggle_pause, state="disabled")
        self.pause_btn.pack(side="left", expand=True, fill="x")
        self.stop_btn = tk.Button(row, text="終了", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", expand=True, fill="x")

        engine = ENGINE_LABEL
        self.status = tk.Label(root, text=f"翻訳エンジン: {engine}\n「範囲を選ぶ」を押してください",
                               justify="left", anchor="nw", wraplength=280)
        self.status.pack(fill="both", expand=True, padx=8)

        self.overlay = None
        self.region = None
        self.paused = False
        self.running = False
        self.prev_blocks = []
        # 裏側の読み取りスレッド → 画面側 への受け渡し箱。
        # Tk と Mac の画面部品はメインの流れからしか触らない決まりなので、
        # 裏側は結果をここに入れるだけにして、画面の更新はメインの流れが行う。
        self.inbox = queue.Queue()
        # 重ね表示ウィンドウの番号（画面側が調べて、裏側が撮影に使う）
        self.capture_window_number = 0

        become_accessory_app()
        root.update()
        self.keep_pinned()
        self.poll_inbox()

    def poll_inbox(self):
        """メインの流れで、受け渡し箱の中身を画面に反映する（約20回/秒）。"""
        # 撮影に使うウィンドウ番号を更新（AppKitへの問い合わせはここだけで行う）
        number = 0
        ov = self.overlay
        if ov is not None and ov.nswin is not None:
            try:
                if ov.nswin.isOnActiveSpace():
                    number = ov.nswin.windowNumber()
            except Exception:
                number = 0
        self.capture_window_number = number

        while True:
            try:
                kind, overlay, payload = self.inbox.get_nowait()
            except queue.Empty:
                break
            if kind == "blocks":
                self.show(overlay, payload)
            elif kind == "status":
                self.set_status(payload)
        self.root.after(50, self.poll_inbox)

    def keep_pinned(self):
        """全ウィンドウの「全デスクトップ表示」を1秒ごとに掛け直す。"""
        try:
            pin_all_windows()
        except Exception as e:
            self.set_status(f"全デスクトップ設定のエラー: {e}")
        self.root.after(1000, self.keep_pinned)

    # --- ボタン ---
    def select(self):
        self.stop()
        RegionSelector(self.root, self.start_watch)

    def start_watch(self, region):
        if not region:
            self.set_status("キャンセルしました")
            return
        self.region = region
        self.overlay = Overlay(self.root, region)
        self.prev_blocks = []
        self.paused = False
        self.running = True
        self.pause_btn.config(state="normal", text="一時停止")
        self.stop_btn.config(state="normal")
        self.set_status("自動で読み取り中")
        threading.Thread(target=self.loop, daemon=True).start()

    def toggle_pause(self):
        self.paused = not self.paused
        self.pause_btn.config(text="再開" if self.paused else "一時停止")
        self.set_status("一時停止中" if self.paused else "自動で読み取り中")

    def stop(self):
        self.running = False
        if self.overlay:
            self.overlay.destroy()
            self.overlay = None
        self.pause_btn.config(state="disabled", text="一時停止")
        self.stop_btn.config(state="disabled")

    # --- 自動で読み取り続ける ---
    def loop(self):
        """裏側のスレッド。撮影・読み取り・翻訳だけを行い、画面には直接触らない。"""
        overlay = self.overlay
        region = self.region
        _x, _y, w, h = region
        while self.running and overlay is self.overlay:
            if not self.paused:
                try:
                    time.sleep(0.06)  # 画面側がウィンドウ番号を更新するのを待つ
                    path = capture_below(self.capture_window_number, *region)
                    blocks = group_blocks(read_lines(path, w, h))
                    # 数字や記号だけのかたまり（所持数など）は訳さず、そのまま見せる
                    blocks = [b for b in blocks if re.search(r"[A-Za-z]{2,}", b["text"])]
                    if blocks and layout_changed(self.prev_blocks, blocks):
                        # 前回と同じ文章のかたまりは訳を引き継ぎ、新しいものだけ訳す
                        todo = [b for b in blocks if "ja" not in b]
                        if todo:
                            for b, ja in zip(todo, translate_many([b["text"] for b in todo])):
                                b["ja"] = ja
                        if OVERLAY_STYLE != "dark":
                            style_blocks(path, w, blocks)  # 元の画面の色を調べておく
                        self.prev_blocks = blocks
                        self.inbox.put(("blocks", overlay, blocks))
                    elif not blocks and self.prev_blocks:
                        self.prev_blocks = []
                        self.inbox.put(("blocks", overlay, []))
                    self.inbox.put(("status", overlay, "自動で読み取り中"))
                except Exception as e:
                    self.inbox.put(("status", overlay, f"エラー: {e}"))
            time.sleep(INTERVAL_SEC)

    def show(self, overlay, blocks):
        if overlay is self.overlay and overlay is not None:
            overlay.set_blocks(blocks)

    def set_status(self, text):
        if self.paused and text == "自動で読み取り中":
            text = "一時停止中"
        engine = ENGINE_LABEL
        self.status.config(text=f"翻訳エンジン: {engine}\n{text}")


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
