"""名前を番号つきの仮の名前に置き換え、元に戻す。通信も保存もしない。"""
import re
from collections import Counter
from dataclasses import dataclass, field

from .detect import COMPANY, HONORIFICS, LEGAL, MAIL, PERSON, PHONE, detect

KINDS = (COMPANY, PERSON, MAIL, PHONE)
_K = "|".join(KINDS)
TAG_RE = re.compile(rf"[【\[［〔]\s*({_K})\s*([0-9０-９]+)\s*[】\]］〕]")
_BARE_RE = re.compile(rf"({_K})\s?([0-9０-９]+)")
_TITLES = "|".join(sorted(map(re.escape, HONORIFICS), key=len, reverse=True))


class AlreadyTagged(ValueError):
    """元の文章に、最初から【会社1】のような書き方がある。"""


@dataclass
class Found:
    name: str
    kind: str
    sure: bool
    known: bool
    spans: list = field(default_factory=list)


def tag(id_):
    return f"【{id_}】"


def core(name):
    """「株式会社青空」→「青空」。同じ会社かどうかを見比べるため。"""
    return re.sub(LEGAL, "", name).strip()


def _short(name):
    """短くて、ほかの言葉の一部になりやすい名前か。"""
    return len(name) == 1 or (len(name) == 2 and re.fullmatch(r"[ぁ-ん]+", name))


def _pattern(name):
    """カタカナや英字の名前が、長い単語の一部に当たらないようにする。"""
    p = re.escape(name)
    for cls in ("ァ-ヴー", "A-Za-z0-9"):
        if re.match(f"[{cls}]", name):
            p = f"(?<![{cls}])" + p
        if re.search(f"[{cls}]$", name):
            p += f"(?![{cls}])"
    return p


def find_names(text, registered, ignore, force=()):
    """registered は (名前, 種類) の一覧。置き換える所を名前ごとにまとめて返す。

    force は人が画面で足した名前。短くても、出てくる所をすべて置き換える。
    """
    ignore = set(ignore)
    names = {n: Found(n, k, True, True) for n, k in registered if n}
    exact = {}  # 短い名前は、名前だと分かった場所だけ
    for h in detect(text):
        n = text[h.start:h.end]
        if n in ignore and n not in names and not (
                h.kind == PERSON and re.match(rf"\s?(?:{_TITLES})", text[h.end:h.end + 8])):
            continue  # 「東」を外した後でも、「東さん」なら人の名前として候補に出す
        f = names.setdefault(n, Found(n, h.kind, h.sure, False))
        f.sure = f.sure or h.sure
        if _short(n):
            exact.setdefault(n, []).append((h.start, h.end))

    spans = []
    for n in names:
        if _short(n) and n not in force:
            spans += [(s, e, n) for s, e in exact.get(n, [])]
            if names[n].known:
                spans += [(m.start(), m.end(), n) for m in
                          re.finditer(rf"(?<![一-龥々]){re.escape(n)}(?=\s?(?:{_TITLES}))", text)]
        else:
            spans += [(m.start(), m.end(), n) for m in re.finditer(_pattern(n), text)]
    used = [False] * len(text)
    for s, e, n in sorted(set(spans), key=lambda x: (x[0] - x[1], x[0])):
        if not any(used[s:e]):
            used[s:e] = [True] * (e - s)
            names[n].spans.append((s, e))
    out = [f for f in names.values() if f.spans]
    for f in out:
        f.spans.sort()
    return out


def loose_words(text, found):
    """隠していないカタカナの言葉と回数。見つけ漏れた会社名に、人が気づけるようにする。"""
    left = list(text)
    for f in found:
        for s, e in f.spans:
            left[s:e] = "\n" * (e - s)
    return Counter(re.findall(r"[ァ-ヴー・]{3,}", "".join(left))).most_common()


def check_untagged(text):
    hits = sorted({m.group() for m in TAG_RE.finditer(text)})
    if hits:
        raise AlreadyTagged("、".join(hits))


def replace(text, found, id_of):
    """id_of は 名前 → 「会社1」。"""
    parts, pos = [], 0
    for s, e, n in sorted((s, e, f.name) for f in found for s, e in f.spans):
        parts += [text[pos:s], tag(id_of[n])]
        pos = e
    return "".join(parts) + text[pos:]


def _norm(m):
    return m.group(1) + str(int(m.group(2)))


def restore(text, name_of, sent=()):
    """name_of は 「会社1」→ 代表の名前。戻り値は (文章, 対応表にない番号, 返事から消えた番号, かっこが消えた番号)。"""
    unknown, seen = [], set()

    def sub(m):
        id_ = _norm(m)
        seen.add(id_)
        if id_ in name_of:
            return name_of[id_]
        if id_ not in unknown:
            unknown.append(id_)
        return m.group()

    bare = sorted({i for m in _BARE_RE.finditer(TAG_RE.sub("", text)) if (i := _norm(m)) in name_of})
    out = TAG_RE.sub(sub, text)
    missing = [i for i in sent if i not in seen and i not in bare]
    return out, unknown, missing, bare
