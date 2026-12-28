"""Translates between PenPal's requests (the form Ollama understands) and engines that speak the OpenAI interface
(Magnitude, Strata) – so reading, assessing and the chat do not know which engine answers."""

import json

ROOM = 4000  # answer room when a request names none


def _effort(think) -> str:
    return think if isinstance(think, str) else "high" if think else "none"


def _messages(msgs: list[dict], schema: dict | None) -> list[dict]:
    out, ids = [], []
    for m in msgs:
        text = m.get("content") or ""
        new = {"role": m["role"], "content": text}
        if m.get("images"):
            new["content"] = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + i}} for i in m["images"]]
            new["content"].append({"type": "text", "text": text})
        if m.get("tool_calls"):
            ids, new["tool_calls"] = [], []
            for c in m["tool_calls"]:
                fn = c.get("function") or {}
                args = fn.get("arguments") or {}
                ids.append(c.get("id") or f"call_{len(out)}_{len(ids)}")
                new["tool_calls"].append({"id": ids[-1], "type": "function", "function": {
                    "name": fn.get("name", ""), "arguments": args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)}})
        if m["role"] == "tool":  # PenPal answers the calls in their order
            new["tool_call_id"] = ids.pop(0) if ids else "call_0"
        out.append(new)
    if schema and out:
        # the form beside the task as well: without it Qwen 4 left out the outer object on every second page (#208)
        hint = "\n\nReturn exactly one JSON object matching this JSON Schema, nothing else:\n" + json.dumps(schema, ensure_ascii=False)
        last = out[-1]
        if isinstance(last["content"], list):
            last["content"][-1]["text"] += hint
        else:
            last["content"] += hint
    return out


def request(body: dict) -> dict:
    o = body.get("options") or {}
    rq = {"model": body["model"], "messages": _messages(body.get("messages") or [], body.get("format")), "stream": True,
          "stream_options": {"include_usage": True}, "temperature": o.get("temperature", 0.2),
          "max_tokens": o.get("num_predict") or ROOM, "reasoning_effort": _effort(body.get("think"))}
    if body.get("format"):
        rq["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": body["format"]}}
    if body.get("tools"):
        rq["tools"] = body["tools"]
    return rq


def message_of(error) -> str:
    """The engine's own words, whatever it wraps them in."""
    return str(error.get("message") or error) if isinstance(error, dict) else str(error)


def missed_the_form(detail: str) -> bool:
    return any(x in detail for x in ("did not return valid JSON", "failed the JSON Schema", "structured output was incomplete"))


class Answer:
    """Turns the engine's stream into Ollama's events, line by line."""

    def __init__(self, clock):
        self.clock, self.t0 = clock, clock()
        self.first, self.usage, self.reason, self.n, self.calls, self.ended = None, {}, None, 0, {}, False

    def feed(self, line: str) -> list[dict]:
        if not line.startswith("data:") or self.ended:
            return [json.loads(line)] if line.startswith("{") and "error" in line else []
        data = line[5:].strip()
        if data == "[DONE]":
            self.ended = True
            return self._end()
        ev = json.loads(data)
        if ev.get("error"):
            return [{"error": message_of(ev["error"])}]
        self.usage = ev.get("usage") or self.usage
        out = []
        for ch in ev.get("choices") or []:
            self.reason = ch.get("finish_reason") or self.reason
            d = ch.get("delta") or {}
            for c in d.get("tool_calls") or []:
                have = self.calls.setdefault(c.get("index", 0), {"id": None, "name": "", "arguments": ""})
                fn = c.get("function") or {}
                have["id"] = c.get("id") or have["id"]
                have["name"] += fn.get("name") or ""
                have["arguments"] += fn.get("arguments") or ""
            think, text = d.get("reasoning_content") or d.get("reasoning") or "", d.get("content") or ""
            if think or text:
                self.first = self.first or self.clock()
                self.n += 1
                out.append({"message": {"content": text, "thinking": think}})
        return out

    def _end(self) -> list[dict]:
        calls = []
        for _, c in sorted(self.calls.items()):
            try:
                args = json.loads(c["arguments"] or "{}")
            except ValueError:
                args = c["arguments"]  # chat.py answers the model that this could not be read
            calls.append({"id": c["id"], "function": {"name": c["name"], "arguments": args}})
        now = self.clock()
        first = self.first or now
        return [{"message": {"content": "", **({"tool_calls": calls} if calls else {})}, "done": True, "done_reason": self.reason,
                 "eval_count": self.usage.get("completion_tokens") or self.n, "prompt_eval_count": self.usage.get("prompt_tokens"),
                 "eval_duration": int(max(now - first, 1e-3) * 1e9), "total_duration": int((now - self.t0) * 1e9)}]


_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool}


def wrong_form(value, schema: dict, at: str = "") -> str | None:
    """Where an answer does not have the form that was asked for (None = it fits). Checked: types, missing fields,
    allowed values – what PenPal's forms use. Something missing is named only when nothing is wrong."""
    faults = list(_faults(value, schema, at))
    return next((f for f in faults if not f.endswith("missing")), faults[0] if faults else None)


def _faults(value, schema: dict, at: str):
    kinds = schema.get("type")
    kinds = kinds if isinstance(kinds, list) else [kinds] if kinds else []

    def is_a(k):
        if k in ("number", "integer"):
            return isinstance(value, (int, float)) and not isinstance(value, bool) and (k == "number" or value == int(value))
        return value is None if k == "null" else isinstance(value, _TYPES.get(k, object))
    if kinds and not any(is_a(k) for k in kinds):
        yield f"{at or 'answer'}: {type(value).__name__} instead of {'/'.join(kinds)}"
        return
    if "enum" in schema and value not in schema["enum"]:
        yield f"{at or 'answer'}: not an allowed value"
    if isinstance(value, dict):
        for k in schema.get("required") or []:
            if k not in value:
                yield f"{at}.{k}: missing"
        for k, sub in (schema.get("properties") or {}).items():
            if k in value:
                yield from _faults(value[k], sub, f"{at}.{k}")
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, x in enumerate(value):
            yield from _faults(x, schema["items"], f"{at}[{i}]")
