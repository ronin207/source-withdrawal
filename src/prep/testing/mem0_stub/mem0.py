"""Throwaway stand-in for mem0 to exercise run_sweep_window.py control flow only.
Window behaviour is emulated: dedup (hash match) only against the 10 nearest memories by token overlap."""
import json, logging, hashlib, itertools, os
log = logging.getLogger("mem0.memory.main")
_ids = itertools.count(1)
class _Hit:
    def __init__(self, r): self.id = r["id"]; self.payload = {"data": r["memory"], "user_id": r["user_id"], **r["metadata"]}
class _VS:
    def __init__(self, mem): self.mem = mem
    def search(self, query, vectors=None, limit=5, filters=None):
        rs = [r for r in self.mem.rows if r["user_id"] == filters["user_id"]]
        rs.sort(key=lambda r: -self.mem._sc(query, r)); return [_Hit(r) for r in rs[:limit]]
class _LLM:
    def generate_response(self, messages=None, **kw):
        txt = messages[-1]["content"]
        sents = [s.strip() + "." for s in txt.split(".") if s.strip()]
        return json.dumps({"memory": [{"text": s} for s in sents]})
class Memory:
    @classmethod
    def from_config(cls, cfg):
        m = cls(); m.llm = _LLM(); m.rows = []
        if not os.getenv("STUB_NO_VS"): m.vector_store = _VS(m)
        return m
    def _sc(self, q, r):
        a, b = set(q.lower().split()), set(r["memory"].lower().split()); base = len(a & b) / (len(b) or 1)
        return base + (1.0 if os.getenv("STUB_DISTRACTORS_FIRST") and "DISTR" in r["memory"] else 0.0)
    def add(self, text, user_id=None, metadata=None, infer=True, prompt=None):
        out = []
        if infer:
            near = self.vector_store.search(text, None, limit=10, filters={"user_id": user_id}) if hasattr(self, "vector_store") else []
            nearh = {hashlib.md5(h.payload["data"].lower().encode()).hexdigest() for h in near}
            facts = [x["text"] for x in json.loads(self.llm.generate_response(messages=[{"content": prompt or ""}, {"content": text}]))["memory"]]
        else:
            nearh, facts = set(), [text]
        for f in facts:
            h = hashlib.md5(f.lower().encode()).hexdigest()
            if infer and h in nearh:
                log.debug("Skipping duplicate memory (hash match): %s", f); continue
            r = {"id": f"id{next(_ids)}", "memory": f, "user_id": user_id, "metadata": dict(metadata or {})}
            self.rows.append(r); out.append({"id": r["id"], "memory": f, "event": "ADD"})
        return {"results": out}
    def search(self, q, filters=None, top_k=10, threshold=0):
        rs = [r for r in self.rows if r["user_id"] == filters["user_id"]]
        rs.sort(key=lambda r: -self._sc(q, r)); return {"results": [dict(r) for r in rs[:top_k]]}
    def get_all(self, filters=None, top_k=100):
        return {"results": [dict(r) for r in self.rows if r["user_id"] == filters["user_id"]][:top_k]}
    def delete(self, rid): self.rows = [r for r in self.rows if r["id"] != rid]
    def close(self): pass
