# 名前の置き換えアプリ

AIに渡す文章から会社名・人名を隠し、返事を元に戻す。Windowsの各自のPCだけで動く。
利用者はコードを書かない。日常の言葉で短く説明し、質問は選択肢つきで1回に1つにする。

## コマンド

- 起動: `start.bat`（試すときは `--port 8799 --data-dir <一時フォルダ>` をつけ、本物の対応表に触らない）
- 全検査: `sh scripts/check.sh`（約30秒。コミット前に自動で動く）
- 見つけ漏れの測定: `.venv/Scripts/python -m bench.measure dev test final blind1 blind2 plain`（plain は隠しすぎの確認）

## 場所

- `app/detect.py` 名前を探す / `masker.py` 置き換えと復元 / `service.py` 確認の流れ / `store.py` 対応表 / `static/` 画面
- `docs/decisions.md` 決定・仮決め・次の一手（最初に読む） / `private/` 仕事に関わるメモ（Gitに入らない） / `docs/rules.md` 動きのルール / `docs/test-cases.md` 検収ケース

## 守ること

- `local-history` ブランチと、`local-` で始まるタグは GitHub に上げない（仕事のメモが入っている）。`git push --all` と `--tags` を使わない
- 実在の会社名・個人名・仕事の文章を、コード・文書・テスト・Gitに入れない。例はすべて架空にする
- `~/.name-masking/` は本物の対応表。読まない、書かない
- 外部と通信する処理を足さない。127.0.0.1 以外で待ち受けない
- 迷ったら隠す側に倒す。見逃しは取り消せない
- 合格の基準（テストの数字）を下げるときは、先に利用者に確認する
- `bench/` の文章に合わせた個別の調整をしない。改善したら、新しい文章を足して測る
- このフォルダを Google ドライブなどの同期フォルダに移さない
