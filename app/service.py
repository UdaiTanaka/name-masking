"""画面からの操作をまとめる。確認が済むまで、対応表には何も書かない。"""
import copy
import threading

from . import masker
from .masker import COMPANY, KINDS


class Service:
    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()

    def _plan(self, text, off, add, choice):
        """置き換えの案を作る。対応表は写しを使うので、保存されたものは変わらない。"""
        masker.check_untagged(text)
        data = copy.deepcopy(self.store.load())
        off = set(off) - {a["name"] for a in add}
        added = {a["name"]: a["kind"] for a in add if a["name"].strip() and a["kind"] in KINDS}
        data["ignore"] = [w for w in data["ignore"] if w not in added]

        saved = {n: e for e in data["entries"] for n in [e["name"], *e["aliases"]]}
        reg = [(n, e["id"].rstrip("0123456789")) for n, e in saved.items()]
        reg += [(n, k) for n, k in added.items() if n not in saved]
        found = masker.find_names(text, reg, data["ignore"], force=set(added))
        hidden = [f for f in found if f.name not in off]
        # 外した名前の中に、隠すべき短い名前が含まれる場合があるので、外した状態で探し直す
        if off:
            keep = [(n, k) for n, k in reg if n not in off]
            found_again = masker.find_names(text, keep, [*data["ignore"], *off], force=set(added))
            hidden = [f for f in found_again if f.name not in off]
        hidden.sort(key=lambda f: f.spans[0])

        ids, by_id = {}, {e["id"]: e for e in data["entries"]}
        for f in hidden:
            if f.name in saved:
                ids[f.name] = saved[f.name]["id"]
        cores = {masker.core(n): e["id"] for n, e in saved.items() if e["id"].startswith(COMPANY)}

        def new_id(name, kind):
            id_ = f"{kind}{data['next'].get(kind, 1)}"
            data["next"][kind] = data["next"].get(kind, 1) + 1
            e = {"id": id_, "name": name, "aliases": []}
            data["entries"].append(e)
            by_id[id_] = e
            return id_

        later = []
        for f in hidden:
            if f.name in ids:
                continue
            pick = choice.get(f.name, "")
            if pick.startswith("as:") and pick[3:] != f.name:
                later.append((f.name, pick[3:], f.kind))
                continue
            kind = pick[4:] if pick.startswith("new:") and pick[4:] in KINDS else f.kind
            c = masker.core(f.name)
            if kind == COMPANY and not pick and c in cores:
                e = by_id[cores[c]]
                ids[f.name] = e["id"]
                # 今回初めて出た会社なら、「株式会社」がつく正式な名前を代表にする
                if e["name"] not in saved and len(f.name) > len(e["name"]):
                    e["aliases"].append(e["name"])
                    e["name"] = f.name
                else:
                    e["aliases"].append(f.name)
                continue
            ids[f.name] = new_id(f.name, kind)
            if kind == COMPANY:
                cores.setdefault(c, ids[f.name])
        for name, target, kind in later:
            id_ = target if target in by_id else ids.get(target)
            if id_:
                ids[name] = id_
                if name not in [by_id[id_]["name"], *by_id[id_]["aliases"]]:
                    by_id[id_]["aliases"].append(name)
            else:
                ids[name] = new_id(name, kind)

        known = set(saved)
        data["ignore"] += [n for n in sorted(off) if n not in known and n not in data["ignore"]]
        return data, found, hidden, ids, by_id

    def _result(self, text, off, add, choice):
        data, found, hidden, ids, by_id = self._plan(text, off, add, choice)
        off = set(off) - {a["name"] for a in add}
        spans = {f.name: f for f in found}
        spans.update({f.name: f for f in hidden})
        rows = []
        for f in spans.values():
            s, e = f.spans[0]
            rows.append({
                "name": f.name, "kind": f.kind, "count": len(f.spans), "known": f.known, "sure": f.sure or f.known,
                "off": f.name in off, "id": ids.get(f.name), "same_as":
                    by_id[ids[f.name]]["name"] if f.name in ids and by_id[ids[f.name]]["name"] != f.name else None,
                "before": text[max(0, s - 14):s].split("\n")[-1], "after": text[e:e + 14].split("\n")[0],
            })
        rows.sort(key=lambda r: (r["sure"], r["known"]))
        out = {
            "masked": masker.replace(text, hidden, ids),
            "places": sum(len(f.spans) for f in hidden),
            "rows": rows,
            "ids": sorted(set(ids.values())),
            "loose": [[w, c] for w, c in masker.loose_words(text, hidden) if w not in off],
            "ignored": [[w, text.count(w)] for w in self.store.load()["ignore"] if w in text and w not in spans],
            "not_found": [a["name"] for a in add if a["name"] not in {f.name for f in hidden}],
        }
        return data, out

    def preview(self, text, off=(), add=(), choice=None):
        with self.lock:
            return self._result(text, off, add, choice or {})[1]

    def confirm(self, text, off=(), add=(), choice=None):
        with self.lock:
            data, out = self._result(text, off, add, choice or {})
            self.store.save(data)
            return out

    def restore(self, text, sent=()):
        with self.lock:
            names = {e["id"]: e["name"] for e in self.store.load()["entries"]}
        out, unknown, missing, bare = masker.restore(text, names, sent)
        return {"text": out, "unknown": unknown,
                "missing": [[i, names.get(i, "")] for i in missing], "bare": bare}

    def entries(self):
        with self.lock:
            d = self.store.load()
        return {"entries": d["entries"], "ignore": d["ignore"], "folder": str(self.store.folder)}

    def remove(self, id_=None, word=None):
        with self.lock:
            d = self.store.load()
            d["entries"] = [e for e in d["entries"] if e["id"] != id_]  # next は戻さない（番号を使い回さない）
            d["ignore"] = [w for w in d["ignore"] if w != word]
            self.store.save(d)
