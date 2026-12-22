"""見つけ漏れを測る。使い方: python -m bench.measure dev|test"""
import sys
import time
from pathlib import Path

from app.detect import detect, load
from app.masker import find_names, loose_words
from bench import blind
from bench.corpus import C_CTX, P_CTX, build


def measure(which):
    text, people, firms = build(which)
    load()
    t = time.time()
    names = find_names(text, [], [])
    sec = time.time() - t
    left = list(text)
    for f in names:
        for s, e in f.spans:
            left[s:e] = "■" * (e - s)
    left = "".join(left)
    real = people + firms
    missed = {n: left.count(n) for n in sorted(set(real)) if n in left}
    # 1文字の名前などは、名前以外の言葉にも含まれるので、文脈つきで数え直す
    missed = {n: c for n in missed if (c := _count(text, left, n))}
    shown = {w for w, _ in loose_words(text, names)}
    unseen = [n for n in missed if n not in shown]  # カタカナの欄にも出ず、人が気づけないもの
    extra = [f.name for f in names if not any(n in f.name or f.name in n for n in real)]
    return dict(chars=len(text), names=len(real), missed=missed, unseen=unseen, extra=extra, rows=len(names), sec=round(sec, 1))


def _count(text, left, name):
    total = 0
    for ctx in sum([*P_CTX.values(), *C_CTX.values(), blind.P_CTX, blind.C_CTX], []):
        sent = ctx.format(name).rstrip("。")
        at = ctx.index("{}")
        i = text.find(sent)
        while i >= 0:
            total += left[i + at:i + at + len(name)] == name
            i = text.find(sent, i + 1)
    return total


def overhide():
    """名前のない普通の文章で、誤って隠すものを数える。"""
    docs = Path(__file__).parent.parent / "docs"
    text = "\n".join((docs / f).read_text(encoding="utf-8") for f in ("study-notes.md", "requirements.md", "decisions.md"))
    found = find_names(text, [], [])
    print("普通の文章", len(text), "文字 / 隠したもの", len(found), "種類", [(f.name, f.kind) for f in found])


if __name__ == "__main__":
    for w in sys.argv[1:] or ["dev"]:
        if w == "plain":
            overhide()
            continue
        r = measure(w)
        print(w, r["chars"], "文字", r["names"], "種類 /", r["sec"], "秒 / 一覧", r["rows"], "行")
        print(" 漏れ", len(r["missed"]), "種類", r["missed"], "/ うち、どの欄にも出ないもの", len(r["unseen"]))
        print(" 名前でないもの", len(r["extra"]), r["extra"])
