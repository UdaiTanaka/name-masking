"""docs/test-cases.md の検収ケース。番号は文書と同じ。名前はすべて架空。"""
import json
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from app import masker
from app.service import Service
from app.store import Store, SyncedFolder

ROOT = Path(__file__).parent.parent


@pytest.fixture
def make(tmp_path):
    def _make(*entries):
        store = Store(tmp_path / "data")
        data = store.load()
        for id_, name, *aliases in entries:
            data["entries"].append({"id": id_, "name": name, "aliases": aliases})
            kind = id_.rstrip("0123456789")
            data["next"][kind] = max(data["next"][kind], int(id_[len(kind):]) + 1)
        store.save(data)
        return Service(store)
    return _make


T1 = "田中商事の佐藤様と、4月の納品について打ち合わせ"


def test_t1_t2(make):
    s = make(("会社1", "田中商事"), ("人物1", "佐藤"))
    r = s.confirm(T1)
    assert r["masked"] == "【会社1】の【人物1】様と、4月の納品について打ち合わせ"
    assert r["places"] == 2
    assert s.restore(r["masked"], r["ids"]) == {"text": T1, "unknown": [], "missing": [], "bare": []}


def test_t3(make):
    r = make(("会社1", "田中商事"), ("人物1", "田中")).preview("田中商事の田中様")
    assert (r["masked"], r["places"]) == ("【会社1】の【人物1】様", 2)


def test_t4(make):
    s = make(("会社1", "株式会社田中商事", "田中商事"))
    r = s.confirm("株式会社田中商事です。田中商事の見積です。")
    assert r["masked"] == "【会社1】です。【会社1】の見積です。"
    assert s.restore(r["masked"])["text"] == "株式会社田中商事です。株式会社田中商事の見積です。"


def test_t5(make):
    r = make(("人物1", "林")).preview("林さんは林業の担当")
    assert (r["masked"], r["places"]) == ("【人物1】さんは林業の担当", 1)


def test_t6(make):
    r = make().preview("株式会社青空、info@example.com、03-0000-0000")
    assert (r["masked"], r["places"], len(r["rows"])) == ("【会社1】、【メール1】、【電話1】", 3, 3)


def test_t7(make):
    r = make(("人物1", "佐藤")).preview("佐藤様、4月10日までに120万円")
    assert (r["masked"], r["places"]) == ("【人物1】様、4月10日までに120万円", 1)


def test_t8(make):
    with pytest.raises(masker.AlreadyTagged, match="会社1"):
        make(("会社1", "田中商事")).preview("【会社1】と田中商事")


def test_t9(make):
    assert make(("会社1", "青空")).restore("[会社1]、【会社１】、【会社 1】")["text"] == "青空、青空、青空"


def test_t10(make):
    assert make(("会社1", "青空"), ("会社10", "大地")).restore("【会社1】と【会社10】")["text"] == "青空と大地"


def test_t11(make):
    r = make(("会社1", "青空")).restore("【会社9】の件")
    assert (r["text"], r["unknown"]) == ("【会社9】の件", ["会社9"])


def test_t12(make):
    s = make(("会社1", "青空"), ("会社2", "大地"), ("人物1", "佐藤"))
    r = s.restore("【会社1】と【会社2】の件", ["会社1", "会社2", "人物1"])
    assert r["missing"] == [["人物1", "佐藤"]]


def test_t13(make, monkeypatch):
    """外へつなごうとしたら失敗させ、1回もないことを確かめる。"""
    tried = []

    def refuse(self, addr, *a):
        tried.append(addr)
        raise OSError("通信は禁止")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: refuse(None, a))
    s = make(("会社1", "田中商事"), ("人物1", "佐藤"))
    r = s.confirm(T1)
    assert s.restore(r["masked"])["text"] == T1
    assert tried == []


@pytest.mark.parametrize("folder", [
    r"C:\Users\someone\Google Drive\data", r"G:\マイドライブ\data", r"C:\Users\someone\OneDrive - Company\data",
    r"C:\Users\someone\Dropbox\data", r"\\server\share\data"])
def test_t14(folder):
    with pytest.raises(SyncedFolder):
        Store(folder)


def test_t15(make, tmp_path):
    s = make()
    s.restore(s.confirm(T1)["masked"])
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert files
    assert not any("4月の納品" in p.read_text(encoding="utf-8") for p in files)


def test_t16(make):
    s = make(("会社1", "青空工業"))
    s.remove("会社1")
    assert s.confirm("大地物産の件")["ids"] == ["会社2"]


def test_t17(make):
    r = make().preview("本日は高橋さんと、青空工業の鈴木部長が参加")
    assert r["masked"] == "本日は【人物1】さんと、【会社1】の【人物2】部長が参加"
    assert len(r["rows"]) == 3


def test_t18(make):
    r = make().preview("高橋さんが来ます。\n" * 30)
    assert [(x["name"], x["count"]) for x in r["rows"]] == [("高橋", 30)]


def test_t19(make):
    s = make()
    text = "みどり商店街の件は高橋さんへ。SunFieldも確認"
    assert "SunField" in [x["name"] for x in s.preview(text)["rows"]]
    assert "SunField" in s.confirm(text, off=["SunField"])["masked"]
    again = s.preview(text)
    assert "SunField" not in [x["name"] for x in again["rows"]]
    assert ["SunField", 1] in again["ignored"]  # 黙って見逃さず、別の欄には出す


# T20（確認前はコピーできない）は画面の動きなので、ブラウザで確かめる。
# 案を見ただけでは、対応表に何も書かれないことはここで確かめる。
def test_t20_preview_saves_nothing(make):
    s = make()
    s.preview("高橋さんの件")
    assert s.entries()["entries"] == []


def _missed(which):
    from bench.measure import measure
    return measure(which)["missed"]


@pytest.mark.parametrize("which", ["dev", "test", "final"])
def test_t21_known_texts(which):
    assert len(_missed(which)) <= 2


@pytest.mark.parametrize("which", ["blind1", "blind2"])
def test_t21_goal(which):
    assert len(_missed(which)) <= 2


# ---- 文書のケース以外 ----

def test_alias_and_kind_choice(make):
    s = make()
    text = "高橋さんと高橋太郎さんは同じ人です"
    r = s.confirm(text, choice={"高橋": "as:高橋太郎"})
    assert r["masked"] == "【人物1】さんと【人物1】さんは同じ人です"
    assert s.entries()["entries"] == [{"id": "人物1", "name": "高橋太郎", "aliases": ["高橋"]}]


def test_same_company_with_and_without_legal_form(make):
    s = make()
    r = s.confirm("青空工業の件です。正式には株式会社青空工業です。")
    assert r["ids"] == ["会社1"]
    assert s.entries()["entries"][0]["name"] == "株式会社青空工業"


def test_added_word_is_hidden_and_remembered(make):
    s = make()
    text = "ムーンライトとの打ち合わせ"
    assert ["ムーンライト", 1] in s.preview(text)["loose"]
    assert s.confirm(text, add=[{"name": "ムーンライト", "kind": "会社"}])["masked"] == "【会社1】との打ち合わせ"
    assert s.preview(text)["masked"] == "【会社1】との打ち合わせ"


def test_ignored_word_comes_back_with_title(make):
    s = make()
    s.confirm("東の倉庫から出荷します。", off=["東"])
    assert s.preview("東の倉庫から出荷します。")["rows"] == []
    assert "【人物1】さん" in s.preview("東さんに聞いてください。")["masked"]


def test_time_words_do_not_split_one_name(make):
    r = make().preview("野村さんの件です。先ほど野村さんも来ました。いま青空工業と交渉中で、青空工業さんは前向きです。")
    assert [(x["name"], x["count"]) for x in r["rows"]] == [("野村", 2), ("青空工業", 2)]


@pytest.mark.parametrize("text, name", [
    ("私うちだと申します", "うちだ"), ("ここからは茜がご説明します。", "茜"), ("去年スカイブリッジで起きたトラブルの件です。", "スカイブリッジ")])
def test_names_hidden_by_clues(make, text, name):
    assert name in [x["name"] for x in make().preview(text)["rows"]]


def test_ordinary_words_are_left_alone(make):
    text = "うちだとその値段では無理ですね。データセンターとカスタマーサポートの件、林業と金属の話は次の行に書きます。"
    assert make().preview(text)["masked"] == text


def test_lost_brackets_are_reported(make):
    r = make(("会社1", "青空")).restore("会社1の件", ["会社1"])
    assert (r["text"], r["bare"], r["missing"]) == ("会社1の件", ["会社1"], [])


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "app", "--no-browser", "--port", str(port),
                          "--data-dir", str(tmp_path_factory.mktemp("srv"))], cwd=ROOT, stdout=subprocess.DEVNULL)
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=20)
            break
        except OSError:
            time.sleep(0.2)
    yield port
    p.terminate()
    p.wait()


def _post(port, path, body, **headers):
    h = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}", **headers}
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(), h)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_server_works_and_refuses_other_sites(server):
    assert _post(server, "/api/confirm", {"text": "高橋さんの件"})[1]["masked"] == "【人物1】さんの件"
    assert _post(server, "/api/entries", {}, Origin="http://evil.example")[0] == 403
    assert _post(server, "/api/entries", {}, Host="evil.example")[0] == 403
    assert _post(server, "/api/entries", {}, **{"Content-Type": "text/plain"})[0] == 403


def test_page_loads_nothing_from_outside():
    for p in (ROOT / "app" / "static").iterdir():
        assert not re.search(r"https?://", p.read_text(encoding="utf-8")), p.name
