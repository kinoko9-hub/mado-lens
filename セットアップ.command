#!/bin/zsh
# 小窓翻訳（Mado Lens）のセットアップ
# ダブルクリックすると、必要な部品のインストールと翻訳用の補助プログラムのビルドを行います。
# 何度実行しても大丈夫です（すでに済んでいる部分は飛ばします）。

cd "$(dirname "$0")"

say_line() { print -- "$1"; }
pause_and_exit() {
  print
  read -k 1 "?何かキーを押すとこの画面を閉じます"
  exit "$1"
}

say_line "=============================================="
say_line " 小窓翻訳（Mado Lens）セットアップ"
say_line "=============================================="
print

# --- 1. macOS のバージョン ---------------------------------------------
mac_major=$(sw_vers -productVersion | cut -d. -f1)
if [ "$mac_major" -lt 15 ]; then
  say_line "⚠ macOS $(sw_vers -productVersion) です。Mac標準の翻訳を使うには macOS 15（Sequoia）以降が必要です。"
  say_line "  このまま続けますが、Apple の翻訳エンジンは使えない可能性があります。"
  print
fi

# --- 2. コマンドラインツール（swiftc のため）------------------------------
say_line "[1/4] 開発ツール（Xcode コマンドラインツール）を確認しています…"
if ! xcode-select -p >/dev/null 2>&1 || ! command -v swiftc >/dev/null 2>&1; then
  say_line "  開発ツールが入っていません。インストール画面を開きます。"
  say_line "  画面の案内に従ってインストールが終わったら、もう一度この「セットアップ.command」を開いてください。"
  xcode-select --install >/dev/null 2>&1
  pause_and_exit 1
fi
say_line "  OK"

# --- 3. Python（3.10 以上・画面部品 tkinter が使えるもの）を探す ----------
say_line "[2/4] Python を探しています…"
PY=""
for c in python3.13 python3.12 python3.11 python3.10 \
         /Library/Frameworks/Python.framework/Versions/3.1[0-9]/bin/python3(N) \
         /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
  p=$(command -v "$c" 2>/dev/null) || continue
  if "$p" -c 'import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
    PY="$p"
    break
  fi
done

if [ -z "$PY" ]; then
  say_line "  使える Python（3.10 以上）が見つかりませんでした。"
  say_line "  これから開くページで「macOS 64-bit universal2 installer」をダウンロードしてインストールし、"
  say_line "  終わったら、もう一度この「セットアップ.command」を開いてください。"
  open "https://www.python.org/downloads/macos/"
  pause_and_exit 1
fi
say_line "  OK（$("$PY" --version)）"

# --- 4. 専用の環境を作り、部品を入れる -------------------------------------
say_line "[3/4] 必要な部品をインストールしています（数分かかることがあります）…"
if [ ! -x ".venv/bin/python" ]; then
  "$PY" -m venv .venv || { say_line "  環境を作れませんでした。"; pause_and_exit 1; }
fi
./.venv/bin/python -m pip install --upgrade pip -q
if ! ./.venv/bin/python -m pip install -r requirements.txt -q; then
  say_line "  部品のインストールに失敗しました。ネットにつながっているか確認して、もう一度開いてください。"
  pause_and_exit 1
fi
say_line "  OK"

# --- 5. Apple 翻訳の補助プログラムをビルド ---------------------------------
say_line "[4/4] 翻訳用の補助プログラムをビルドしています（初回は1〜3分ほどかかります）…"
if [ ! -x "apple_translate" ] || [ "apple_translate.swift" -nt "apple_translate" ]; then
  if ! swiftc -O apple_translate.swift -o apple_translate; then
    say_line "  ビルドに失敗しました。macOS 15 以降か確認してください。"
    say_line "  （Apple の翻訳が使えなくても、README の DeepL / Argos の手順でほかのエンジンを使えます）"
    pause_and_exit 1
  fi
fi
say_line "  OK"

chmod +x "小窓翻訳を起動.command" 2>/dev/null

print
say_line "=============================================="
say_line " セットアップが完了しました！"
say_line "=============================================="
print
say_line "最後に、一度だけ次の設定をしてください（いま設定画面を開きます）:"
say_line "  「言語と地域」の下のほうにある「翻訳言語…」を押し、"
say_line "  「英語」と「日本語」をダウンロードしてください。"
print
say_line "使うときは「小窓翻訳を起動.command」をダブルクリックします。"
say_line "初回は「画面収録」の許可を求められるので、「ターミナル」を許可してから、"
say_line "ターミナルを終了（⌘Q）して、もう一度起動してください。"
open "x-apple.systempreferences:com.apple.Localization-Settings.extension" 2>/dev/null
pause_and_exit 0
