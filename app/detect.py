"""文章から、人名・会社名・メール・電話番号らしい所を探す。通信はしない。"""
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from .words import AMBIGUOUS_KANA, COMMON_KATAKANA, KNOWN_TOOLS, ONE_CHAR_COMMON, SURNAME_KANA

PERSON, COMPANY, MAIL, PHONE = "人物", "会社", "メール", "電話"

ORG_LABELS = {
    "Organization_Other", "Company", "Company_Group", "Corporation_Other",
    "Show_Organization", "Political_Organization_Other", "Sports_Organization_Other",
    "Pro_Sports_Organization", "Ethnic_Group_Other", "International_Organization",
    "School", "Research_Institute", "Government", "Public_Institution",
}
HONORIFICS = {
    "さん", "様", "さま", "氏", "くん", "君", "ちゃん", "殿", "先生",
    "部長", "課長", "係長", "主任", "社長", "専務", "常務", "会長", "店長",
    "所長", "工場長", "次長", "室長", "本部長", "取締役", "副社長", "リーダー", "マネージャー",
}
# 敬称の前に来ても名前ではない言葉
NOT_NAMES = set("""
皆 みな みんな お客 客 お客様 神 仏 お母 お父 お兄 お姉 母 父 兄 姉 奥 旦那 娘 息子 お子 お嬢
お疲れ ご苦労 担当 担当者 ご担当 ご担当者 業者 先方 相手 相手方 弊社 御社 貴社 当社 自社 他社 各社 会社
営業 総務 経理 人事 開発 製造 技術 品質 購買 企画 広報 法務 情報 事業 支店 工場 現場 部 課 係 副 元 前 新
代表 取締役 代表取締役 執行役員 本部 各 両 同 チーム プロジェクト グループ 上司 部下 新人 先輩 後輩 学生 患者
取引先 お得意 得意先 仕入先 問屋 職人 大家 運転手 警備員 受付 事務 監督 女性 男性 何 誰 どなた 議事録 資料 見積 見積書 契約書 請求書 会議室 打ち合わせ
""".split())
ORG_SUFFIX = (
    "ホールディングス|コーポレーション|エンジニアリング|システムズ|テクノロジーズ|テクノロジー|ソリューションズ|"
    "フーズ|ロジスティクス|製作所|製造所|研究所|工務店|不動産|信用金庫|設計事務所|法律事務所|会計事務所|"
    "商事|物産|工業|産業|興業|製薬|薬品|建設|建築|電機|電気|電子|銀行|運輸|運送|通運|倉庫|物流|食品|"
    "印刷|出版|商店|商会|精機|精密|重工|鉄工|鋼業|化学|化成|紡績|繊維|証券|保険|急便|酒造|水産|農園|"
    "大学|高校|病院|組合|財団|協会|自動車|石油|紙業|木材|塗装|設備|警備|観光|百貨店"
)
LEGAL = "株式会社|有限会社|合同会社|一般社団法人|一般財団法人|医療法人|学校法人|（株）|\\(株\\)|㈱|（有）|\\(有\\)"
_ORG_SUFFIX_RE = re.compile(f"(?:{ORG_SUFFIX})$")
_LEGAL_RE = re.compile(LEGAL)
# 「食品」「情報産業」のように、会社名ではなく一般の言葉になる組み合わせ
GENERIC_ORG_HEAD = set("""
弊社 御社 貴社 当社 自社 他社 各社 地方 都市 大手 中小 地元 国内 海外 総合 冷凍 健康 加工 一般 専門 小売 製造 建設 情報
サービス 観光 自動車 生命 損害 火災 医療 社会 雇用 介護 健康保険 労働 協同 業務 空調 生産 電気 防犯 安全 給排水 外壁 有機 無機
国立 私立 総合病院 関連 主要 基幹 重要 地域 住宅 木造 新規 既存 外部 内部 この その あの 弊社の 伝統 主力 成長 新
""".split())

# 1文字の名字。前後の形が名前らしいときだけ候補にする
ONE_CHAR_SURNAMES = set(
    "林森原東辻金李関南岡星王陳菅堺谷岸堀沢澤西北泉杉桂柳秦萩榊浜濱畑旭宮峰牧梶橘榎楠椿滝窪脇芦蔡許張周呉朴崔鄭趙黄楊劉孫曹梁宋唐馮乾巽伴嵐")
# よく使う英字の言葉。これ以外の、大文字を含む英字は会社名の候補にする
COMMON_LATIN = set("""
ai it pc ok ng web excel word pdf url csv qr id pos erp crm sns app usb hdd ssd cpu gpu lan vpn wifi zoom teams slack google windows
mac iphone android gmail outlook powerpoint pr hr kpi roi qa qc cad iso jis faq tv cd dvd am pm line youtube python sql api html m kg cm mm
km ml cc gb mb tb b2b b2c dx rfp nda sla ec dm cm bgm ceo cfo cto coo pdca todo fax tel
""".split())

_MAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
_PHONE_RE = re.compile(
    r"(?<![\d\-])(?:\+81[\- ]?\d{1,4}|\(0\d{1,4}\)|0\d{1,4})[\- ]?\d{1,4}[\- ]?\d{3,4}(?![\d\-])")


@dataclass(frozen=True)
class Hit:
    start: int
    end: int
    kind: str
    sure: bool  # 手がかりが強いか。弱いものは確認一覧の上に出す


def flatten(text):
    """全角の英数字と記号を半角にそろえる。文字の位置は変えない。"""
    out = []
    for c in text:
        n = unicodedata.normalize("NFKC", c)
        out.append(n if len(n) == 1 else c)
    return re.sub("[‐‑–—−]", "-", "".join(out))


def _chunks(text, size=800, overlap=40):
    pos = 0
    while pos < len(text):
        end = min(pos + size, len(text))
        nxt = end
        if end < len(text):
            cut = max(text.rfind(c, pos + size // 2, end) for c in "\n。")
            if cut > 0:
                end = nxt = cut + 1
            else:
                nxt = end - overlap
        yield pos, text[pos:end]
        pos = nxt


_nlp = None


def load():
    global _nlp
    if _nlp is None:
        import spacy
        _nlp = spacy.load("ja_ginza")
    return _nlp


@lru_cache(maxsize=1)
def _dictionary():
    from sudachipy import Dictionary
    return Dictionary()


@lru_cache(maxsize=20000)
def _dict_tags(word):
    """辞書に載っている、その言葉のすべての種類。文脈での読み違いを補うため。"""
    return frozenset("-".join(m.part_of_speech()[1:4]) for m in _dictionary().lookup(word))


def _can_be_person(word):
    return any(t.startswith(("固有名詞-人名-姓", "固有名詞-人名-名")) for t in _dict_tags(word))


def _is_noun(tok):
    return tok.tag_.startswith(("名詞", "接頭辞", "接尾辞-名詞的", "形状詞")) and tok.tag_ != "名詞-数詞"


def _is_name_tag(tok):
    return tok.tag_.startswith("名詞-固有名詞-人名")


def _in_doc(doc):
    """「先ほど野村」「いま青空工業」のように、前についた時の言葉を外して返す。"""
    for i, j, kind, why in _raw_in_doc(doc):
        while i + 1 < j and doc[i].tag_.endswith("副詞可能"):
            i += 1
        yield i, j, kind, why


def _raw_in_doc(doc):
    n = len(doc)
    for e in doc.ents:
        if e.label_ == "Person":
            yield e.start, e.end, PERSON, "ner"
        elif e.label_ in ORG_LABELS:
            yield e.start, e.end, COMPANY, "ner"

    # 辞書に人名として載っている言葉
    i = 0
    while i < n:
        if _is_name_tag(doc[i]):
            j = i
            while j < n and _is_name_tag(doc[j]):
                j += 1
            yield i, j, PERSON, "dict"
            i = j
        else:
            i += 1

    for i, tok in enumerate(doc):
        # 敬称や役職の前
        pair = tok.text + (doc[i + 1].text if i + 1 < n else "")  # 「課」「長」と分かれることがある
        if i > 0 and (tok.text in HONORIFICS or pair in HONORIFICS):
            j = i
            while j > 0 and i - j < 5 and doc[j - 1].text not in HONORIFICS and (
                    _is_noun(doc[j - 1]) or doc[j - 1].text in "・ー"):
                j -= 1
            if j < i:
                yield j, i, PERSON, "title"
            elif re.fullmatch(r"[ぁ-んァ-ヴー一-龥々]{1,6}", doc[i - 1].text) and not doc[i - 1].tag_.startswith(
                    ("助詞", "助動詞", "補助記号", "代名詞", "連体詞", "接続詞", "感動詞")):
                yield i - 1, i, PERSON, "title"
        # 1文字の人名が、助詞や「です」の前に単独で出てくる
        if tok.text in ONE_CHAR_SURNAMES and i + 1 < n and (
                i == 0 or not _is_noun(doc[i - 1]) or doc[i - 1].tag_.endswith("可能")) and doc[i + 1].tag_.startswith(
                ("助詞", "助動詞", "補助記号")):
            yield i, i + 1, PERSON, "one"
        # 地名や普通の言葉と同じ形の人名が、人がすることの主語や相手になっている
        if re.fullmatch("[一-龥々]+", tok.text) and tok.text not in ONE_CHAR_COMMON and _is_noun(tok) and (
                i == 0 or not _is_noun(doc[i - 1]) or doc[i - 1].tag_.endswith("可能")) and _can_be_person(tok.text):
            rest = doc.text[tok.idx + len(tok.text):]
            before = doc.text[max(0, tok.idx - 6):tok.idx]
            if _PERSON_AFTER.match(rest) or _PERSON_BEFORE.search(before):
                yield i, i + 1, PERSON, "cue"
        # 「〇〇工業」「〇〇銀行」など
        if _is_noun(tok) and _ORG_SUFFIX_RE.search(tok.text):
            j = i
            while j > 0 and i - j < 4 and (_is_noun(doc[j - 1]) or doc[j - 1].text in "・ー"):
                j -= 1
            body = doc[j:i + 1].text
            head = _ORG_SUFFIX_RE.sub("", body)
            if head and head not in GENERIC_ORG_HEAD and head not in NOT_NAMES:
                yield j, i + 1, COMPANY, "suffix"


_KANA_TITLE = "|".join(sorted(HONORIFICS, key=len, reverse=True))
_PERSON_AFTER = re.compile(
    r"と申し|でございます|ですが|ですけど|です[。、]?(?:よろしく|\n|$)|(?:が|は|も|から)(?:説明|ご説明|補足|担当|確認|対応|発言|報告|司会|一番|言っ|言う|話し|行[きっく]|作[りっる]|まとめ)"
    r"|と(?:話|相談|私)|に(?:聞|相談|頼|確認し|任せ|伝え|声)|まで(?:聞|連絡)|の(?:意見|話だと|言う|提案)")
_PERSON_BEFORE = re.compile(r"(?:担当は|担当の|前任の|後任は|後任の|窓口は|上司の|部下の|同僚の|司会は|司会の)$")


def _kana_surnames(text):
    """ひらがなで書かれた名字。「うちだ」のように普通の言葉と重なるものは、強い手がかりがあるときだけ。"""
    for m in re.finditer(rf"(?=([ぁ-ん]{{3,5}})(?:{_KANA_TITLE}|と申し|で[すし]|でございます|[がはもにのをと、。\n]|から|まで|$))", text):
        for size in range(len(m.group(1)), 2, -1):
            word = m.group(1)[:size]
            if word not in SURNAME_KANA and not (size >= 4 and any(
                    t.startswith("固有名詞-人名-姓") for t in _dict_tags(word))):
                continue
            s, e = m.start(1), m.start(1) + size
            after, before = text[e:e + 6], text[max(0, s - 1):s]
            strong = re.match(rf"{_KANA_TITLE}|と申し|でございます", after)
            weak = re.match(r"で[すし]|[がはもにのをと、。\n]|から|まで|$", after)
            clear = not re.match("[ぁ-ん]", before) or before in "はのとがに"
            if strong or (weak and word not in AMBIGUOUS_KANA and (size >= 4 or clear)):
                yield s, e, bool(strong)
                break


def _katakana_names(text):
    """普通の仕事の言葉ではないカタカナ。会社や店の名前の候補にする。"""
    for m in re.finditer(r"[ァ-ヴー]{3,}", text):
        w = m.group()
        if w in COMMON_KATAKANA or w in KNOWN_TOOLS or _made_of_common(w):
            continue
        tags = _dict_tags(w)
        if not tags or all(t.startswith("固有名詞") for t in tags):
            yield m.span()


@lru_cache(maxsize=5000)
def _made_of_common(word):
    """「データセンター」のように、よく使う言葉をつないだだけか。"""
    ok = [True] + [False] * len(word)
    for e in range(2, len(word) + 1):
        ok[e] = any(ok[s] and word[s:e] in COMMON_KATAKANA for s in range(e - 1))
    return ok[-1]


def _legal_names(text):
    """「株式会社」などの前後につながる名前。"""
    word = r"[一-龥々ァ-ヴーA-Za-z0-9&・]{1,20}"
    for m in _LEGAL_RE.finditer(text):
        after = re.compile(rf"{word}|[ぁ-ん]{{2,8}}?(?=[のはがにをとへもで、。\s]|さん|様|$)").match(text, m.end())
        before = re.search(rf"{word}$", text[max(0, m.start() - 20):m.start()])
        if after:
            yield m.start(), after.end()
        elif before:
            yield m.start() - len(before.group()), m.end()


def _clean(text, s, e, kind):
    """前後の余分な文字を落とす。名前でなければ None。"""
    while s < e and text[s] in " 　\n\t、。・「」『』（）()ー":
        s += 1
    while s < e and text[e - 1] in " 　\n\t、。・「」『』（）()":
        e -= 1
    word = text[s:e]
    if kind == PERSON:
        for h in sorted(HONORIFICS, key=len, reverse=True):
            if word.endswith(h) and len(word) > len(h):
                e -= len(h)
                word = text[s:e]
                break
    if not word or "\n" in word or word in NOT_NAMES or word in HONORIFICS or re.fullmatch(r"[\d\W_]+", word):
        return None
    if any(word.endswith(h) and word[:-len(h)] in NOT_NAMES for h in HONORIFICS):
        return None
    if _LEGAL_RE.fullmatch(word) or _ORG_SUFFIX_RE.fullmatch(word):
        return None
    if kind == PERSON and re.fullmatch(r"[ぁ-ん]", word):
        return None
    return s, e


@lru_cache(maxsize=1)  # 一覧を直すたびに探し直さないため。メモリの中だけに残る
def detect(text):
    """重なりのない Hit を、前から順に返す。"""
    flat = flatten(text)
    found = {}

    def add(s, e, kind, why):
        found.setdefault((s, e), []).append((kind, why))

    fixed = [Hit(*m.span(), MAIL, True) for m in _MAIL_RE.finditer(flat)]
    fixed += [Hit(*m.span(), PHONE, True) for m in _PHONE_RE.finditer(flat)
              if 9 <= len(re.sub(r"\D", "", m.group())) <= 12]

    parts = list(_chunks(text))
    for (base, _), doc in zip(parts, load().pipe((p for _, p in parts), batch_size=8)):
        for i, j, kind, why in _in_doc(doc):
            s = base + doc[i].idx
            e = base + doc[j - 1].idx + len(doc[j - 1].text)
            add(s, e, kind, why)
    for s, e in _legal_names(text):
        add(s, e, COMPANY, "legal")
    for s, e, strong in _kana_surnames(text):
        add(s, e, PERSON, "kana")
        if strong:
            add(s, e, PERSON, "title")
    for s, e in _katakana_names(text):
        add(s, e, COMPANY, "katakana")
    # 「〇〇社」
    for m in re.finditer(r"([ァ-ヴーA-Za-z0-9]{2,}|[一-龥]{2,4})社(?![一-龥])", text):
        if m.group(1) not in NOT_NAMES and _dict_tags(m.group()) == frozenset() and (
                not re.fullmatch("[一-龥]+|[0-9]+", m.group(1)) or _can_be_person(m.group(1))):
            add(*m.span(1), COMPANY, "sha")
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9&]+(?:[ .\-][A-Z][A-Za-z0-9&]+)*", flat):
        if re.search("[A-Z]", m.group()) and m.group().lower() not in COMMON_LATIN:
            add(*m.span(), COMPANY, "latin")

    cands = []
    for (s, e), votes in found.items():
        kinds = {k for k, _ in votes}
        whys = {w for _, w in votes}
        firm = {w for k, w in votes if k == COMPANY}
        if PERSON in kinds and firm == {"katakana"}:
            kinds = {PERSON}
        kind = COMPANY if (COMPANY in kinds or _ORG_SUFFIX_RE.search(text[s:e])) else PERSON
        span = _clean(text, s, e, kind)
        if span:
            sure = len(whys) >= 2 or "legal" in whys
            cands.append(Hit(*span, kind, sure))

    # 連絡先を優先し、次に長いものを優先する
    out, used = [], [False] * len(text)
    for h in fixed + sorted(cands, key=lambda h: (h.start - h.end, not h.sure, h.start)):
        if not any(used[h.start:h.end]):
            used[h.start:h.end] = [True] * (h.end - h.start)
            out.append(h)
    return sorted(out, key=lambda h: h.start)
