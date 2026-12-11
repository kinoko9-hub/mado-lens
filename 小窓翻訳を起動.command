#!/bin/zsh
# ダブルクリックで小窓翻訳を起動する
cd "$(dirname "$0")"

# 使う Python を順に探す
candidates=(
  "$MADO_PYTHON"                                   # 自分で指定したい場合
  "./.venv/bin/python"                             # README の手順で作った環境
  $HOME/.asdf/installs/python/*/envs/mado/bin/python(N)
  "$HOME/anaconda3/envs/mado/bin/python"
  "$HOME/miniconda3/envs/mado/bin/python"
  "$HOME/opt/anaconda3/envs/mado/bin/python"
)

PY=""
for c in "${candidates[@]}"; do
  if [ -n "$c" ] && [ -x "$c" ]; then
    PY="$c"
    break
  fi
done

if [ -z "$PY" ]; then
  echo "使える Python 環境が見つかりませんでした。"
  echo "README の「インストール」の手順で .venv を作ってください。"
  read -k 1 "?何かキーを押すと閉じます"
  exit 1
fi

"$PY" mado_honyaku.py
