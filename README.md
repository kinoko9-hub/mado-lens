# Mado Lens — real-time screen translation overlay for macOS

**Translate any on-screen English into Japanese, right where it appears — free, unlimited and offline.**

Mado Lens watches an area of your Mac screen, reads the text with Apple's built-in OCR, translates it with Apple's on-device translation engine, and lays the translation over the original text. Clicks pass straight through the overlay, so you can keep playing a game or reading a comic while it translates.

[日本語の説明はこちら](#日本語)

<!-- Add a demo GIF here: ![demo](docs/demo.gif) -->

## Features

- **In-place overlay** – each block of text gets its own translation label at the original position (like a translation lens), not a separate popup window
- **Real-time** – re-reads the selected area automatically and only re-translates when the text changes
- **Click-through** – the overlay ignores the mouse, so buttons underneath still work
- **Free and unlimited** – uses Apple's on-device Translation framework; no API key, no quota, no subscription
- **Offline and private** – screen captures and text never leave your Mac
- **Works everywhere** – follows you across Spaces (desktops) and appears above full-screen apps
- **Optional engines** – DeepL (your own API key) or Argos Translate

## How it compares

| | Mado Lens | Popup-style OCR translators | Windows tools (e.g. Translumo) |
|---|---|---|---|
| macOS | Yes | Yes | No |
| Translation placed over the original text | Yes | No (separate popup) | Varies |
| Watches an area in real time | Yes | No (one shot) | Yes |
| Free and unlimited | Yes (Apple on-device) | Varies | Yes |

## Requirements

- macOS 15 (Sequoia) or later (Apple's Translation framework)
- Python 3.10+ (tested with 3.12)
- Xcode Command Line Tools (to build the small Swift helper)
- Tested on a MacBook Air (M1, 8 GB), macOS 15.6

## Installation

```bash
git clone https://github.com/kinoko9-hub/mado-lens.git
cd mado-lens

# Python environment
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

# Build the Apple Translation helper
xcode-select --install   # only if swiftc is missing
swiftc -O apple_translate.swift -o apple_translate
```

Then download the translation languages once:
**System Settings → General → Language & Region → Translation Languages… → download English and Japanese.**

## Usage

```bash
source .venv/bin/activate
python mado_honyaku.py
```

Or double-click `小窓翻訳を起動.command` (run `chmod +x 小窓翻訳を起動.command` once first).

1. Click **範囲を選ぶ** (select area) in the small control panel
2. Drag over the text you want translated (Esc to cancel)
3. Translations appear on top of the original text and update automatically
4. **一時停止** pauses, **終了** removes the overlay

On first use, macOS asks for **Screen Recording** permission for the app you launched it from (Terminal, VS Code, etc.). Allow it and restart that app.

## Settings

Edit the constants at the top of `mado_honyaku.py`:

| Setting | Default | Meaning |
|---|---|---|
| `INTERVAL_SEC` | `0.5` | Seconds between re-reads (lower = faster, more CPU) |
| `OVERLAY_ALPHA` | `0.88` | Opacity of the translation labels |
| `FONT_MAX`, `FONT_MIN` | `20`, `9` | Font size range (labels shrink to fit) |
| `ENGINE` | `"auto"` | `"apple"`, `"deepl"`, `"argos"` or `"auto"` |

`auto` uses Apple if `apple_translate` exists, then DeepL if a key is set, then Argos.

To use DeepL, put your API key in a file named `deepl_key.txt` next to the script (it is git-ignored). Never commit it.

## FAQ

**Is it free?** Yes. With the Apple engine there is no API key, no character limit and no cost.

**Does it need the internet?** No. OCR and translation both run on your Mac once the language packs are downloaded.

**Does it work on full-screen games?** Usually. If the overlay does not appear, switch the game to windowed or borderless mode.

**Can I click buttons under the translation?** Yes. The overlay is click-through.

**Which languages?** English → Japanese today. The source and target are set in `apple_translate.swift` and can be changed to any pair Apple supports.

**Why not translate word by word?** English and Japanese word order differ, so Mado Lens groups nearby lines into blocks and translates whole sentences.

## How it works

1. Capture the selected area, excluding its own overlay (Quartz)
2. Recognise text lines and their positions (Apple Vision via `ocrmac`)
3. Group nearby lines into blocks
4. Skip if the text has not changed; otherwise translate new blocks (cached)
5. Draw one label per block in a transparent, click-through window

`apple_translate` is a tiny Swift helper that keeps an Apple `TranslationSession` open and talks to Python over stdin/stdout as JSON lines.

## Limitations

- Large CPU use if `INTERVAL_SEC` is very low
- Stylised or handwritten fonts (some comics, games) may not be recognised well
- Multi-monitor setups: tested on the main display only

## License

MIT

---

## 日本語

# Mado Lens（小窓翻訳）— Mac 用リアルタイム画面翻訳オーバーレイ

**画面上の英語を、その場所に重ねて日本語に翻訳します。無料・無制限・オフラインで動きます。**

Mac の画面の指定した範囲を見張り、Mac 標準の OCR で文字を読み取り、Mac 標準の端末内翻訳（Apple Translation）で翻訳して、元の英文の上に訳を重ねて表示します。訳はクリックをすり抜けるので、ゲームを遊びながら、漫画を読みながら使えます。

### 特徴

- **元の位置に重ねて表示**：別ウィンドウのポップアップではなく、文章のかたまりごとに、元の場所へ訳の札を貼ります（翻訳レンズ風）
- **リアルタイム**：範囲を自動で読み取り直し、文字が変わったときだけ訳し直します
- **クリックすり抜け**：訳の下にあるボタンもそのまま押せます
- **無料・無制限**：Mac 標準の端末内翻訳を使うので、API キーも文字数制限も月額料金もありません
- **オフライン・プライバシー**：画面も文字も Mac の外に出ません
- **どこでも使える**：デスクトップ（操作スペース）を切り替えてもついてきて、全画面アプリの上にも表示されます
- **ほかのエンジンも選べる**：DeepL（自分の API キー）、Argos Translate

### 必要なもの

- macOS 15（Sequoia）以降
- Python 3.10 以降（3.12 で動作確認）
- Xcode コマンドラインツール（Swift の補助プログラムのビルド用）
- 動作確認：MacBook Air（M1、8GB）、macOS 15.6

### インストール

```bash
git clone https://github.com/kinoko9-hub/mado-lens.git
cd mado-lens

python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

xcode-select --install   # swiftc がない場合だけ
swiftc -O apple_translate.swift -o apple_translate
```

最初に一度だけ、翻訳データを入れてください。
**システム設定 → 一般 → 言語と地域 → 翻訳言語… → 英語と日本語をダウンロード**

### 使い方

```bash
source .venv/bin/activate
python mado_honyaku.py
```

または `小窓翻訳を起動.command` をダブルクリックします（最初に一度 `chmod +x 小窓翻訳を起動.command` を実行してください）。

1. 操作パネルの「範囲を選ぶ」を押す
2. 訳したい英文をドラッグで囲む（esc でキャンセル）
3. 元の英文の上に訳が重なって表示され、自動で更新される
4. 「一時停止」で止め、「終了」で重ね表示を消す

初回は、起動したアプリ（ターミナルや VS Code など）に「画面収録」の許可が求められます。許可したあと、そのアプリを再起動してください。

### よくある質問

**無料ですか？** はい。Apple のエンジンを使えば、API キーも文字数制限も費用もかかりません。

**ネットは必要ですか？** いいえ。翻訳データをダウンロードしたあとは、読み取りも翻訳も Mac の中で完結します。

**全画面のゲームでも使えますか？** たいてい使えます。表示されない場合は、ゲームをウィンドウモードかボーダーレスにしてください。

**訳の下のボタンは押せますか？** はい。訳はクリックをすり抜けます。

**ほかの言語にも使えますか？** 今は英語→日本語です。`apple_translate.swift` の言語指定を変えれば、Apple が対応しているほかの組み合わせにもできます。

### ライセンス

MIT
