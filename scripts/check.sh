#!/bin/sh
# すべての検査。時間のかかる「見つけ漏れの測定」は、ほかのテストと同時に動かす。
cd "$(dirname "$0")/.." || exit 1
export PYTHONUTF8=1
PY=.venv/Scripts/python
out=$(mktemp); out2=$(mktemp)
$PY -m pytest -k "t21 and known" -p no:cacheprovider > "$out" 2>&1 & bg=$!
$PY -m pytest -k "t21 and goal" -p no:cacheprovider > "$out2" 2>&1 & bg2=$!
$PY -m pytest -k "not t21" -p no:cacheprovider; a=$?
wait $bg; b=$?
wait $bg2; c=$?
cat "$out" "$out2"; rm -f "$out" "$out2"
[ $a -eq 0 ] && [ $b -eq 0 ] && [ $c -eq 0 ]
