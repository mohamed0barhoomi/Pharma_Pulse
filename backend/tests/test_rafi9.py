"""Rafik: tools give real data and refuse anything outside their list; the agent loop is tested with a scripted
stand-in for the Claude service (no key and no internet needed), so only the model's wording is not covered here."""
import asyncio
import json
from types import SimpleNamespace as NS

from app.rafi9 import agent, tools


def call(name, args, lang="en"):
    ctx = {"lang": lang, "actions": []}
    out, is_error = tools.run(name, args, ctx)
    return json.loads(out), is_error, ctx


# ---------------------------------------------------------------- tools
def test_tools_return_the_same_figures_as_the_pages(client):
    page = client.post("/api/bi/sales", json={"filters": {}}).json()
    revenue = next(k["value"] for k in page["kpis"] if k["id"] == "revenue")
    out, is_error, _ = call("get_page", {"page": "sales"})
    assert not is_error and out["data_as_of"] == page["as_of"]
    assert any(abs((k.get("value") or 0) - revenue) < 0.01 for k in out["kpis"])
    out, is_error, _ = call("query_data", {"dataset": "sales", "metrics": ["revenue_excl_vat"]})
    assert not is_error and str(round(revenue, 3)) in json.dumps(out)


def test_tools_refuse_free_sql_and_unknown_things():
    for name, args in [("query_data", {"dataset": "sales", "metrics": ["revenue_excl_vat"], "sql": "DROP TABLE x"}),
                       ("query_data", {"dataset": "sales", "metrics": ["margin"]}),
                       ("query_data", {"dataset": "sys.tables", "metrics": ["revenue_excl_vat"]}),
                       ("run_sql", {"query": "SELECT 1"}),
                       ("get_page", {"page": "../../etc"})]:
        out, is_error, _ = call(name, args)
        assert is_error, (name, args)
    assert not any("sql" in t["name"].lower() for t in tools.TOOLS)
    for t in tools.TOOLS:
        assert t["input_schema"]["additionalProperties"] is False


def test_prediction_tool_never_fills_a_missing_input():
    rec = call("find_records", {"model": "payment_days"})[0]["items"]
    paid = next(i for i in rec if i["meta"]["paid"])
    out, is_error, _ = call("run_prediction", {"model": "payment_days", "record": paid["id"]})
    assert is_error and "supplier_balance" in json.dumps(out)


def test_ui_actions_are_checked():
    out, is_error, ctx = call("ui_action", {"action": "highlight", "page": "sales", "visual_id": "top_products"})
    assert not is_error and ctx["actions"] == [{"action": "highlight", "page": "sales", "visual": "top_products"}]
    out, is_error, ctx = call("ui_action", {"action": "highlight", "page": "sales", "visual_id": "does_not_exist"})
    assert is_error and not ctx["actions"]


# ---------------------------------------------------------------- agent loop with a scripted Claude
class FakeStream:
    def __init__(self, response, texts):
        self.response, self.texts = response, texts

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def __aiter__(self):
        async def gen():
            for t in self.texts:
                yield NS(type="text", text=t)
        return gen()

    async def get_final_message(self):
        return self.response


class FakeClaude:
    """Plays back prepared replies and records every request, so the test can read exactly what was sent."""
    def __init__(self, replies):
        self.replies, self.requests = list(replies), []
        self.messages = NS(stream=self.stream)

    def stream(self, **kw):
        self.requests.append(json.loads(json.dumps(kw["messages"])) and {**kw, "messages": json.loads(json.dumps(kw["messages"]))})
        content, stop = self.replies.pop(0)
        usage = NS(input_tokens=100, output_tokens=20, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return FakeStream(NS(content=content, stop_reason=stop, usage=usage), [b.text for b in content if b.type == "text"])


def think():
    return NS(type="thinking", thinking="", signature="sig-123")


def use(i, name, args):
    return NS(type="tool_use", id=f"toolu_{i}", name=name, input=args)


def say(text):
    return NS(type="text", text=text)


def run_chat(cid, text, client, context=None):
    async def go():
        return [e async for e in agent.chat(cid, text, context or {"page": "sales", "lang": "en", "filters": {}}, client=client)]
    return asyncio.run(go())


def test_agent_runs_tools_and_keeps_history_intact(client):
    cid = "test-conversation-1"
    fake = FakeClaude([
        ([think(), use(1, "get_page", {"page": "sales"}), use(2, "ui_action", {"action": "highlight", "page": "sales", "visual_id": "revenue_by_month"})], "tool_use"),
        ([think(), say("Revenue is on screen.")], "end_turn"),
        ([say("Second answer.")], "end_turn"),
    ])
    events = run_chat(cid, "How is revenue?", fake)
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done" and "error" not in kinds
    assert [e["name"] for e in events if e["type"] == "tool" and e["state"] == "start"] == ["get_page", "ui_action"]
    assert [e["action"]["visual"] for e in events if e["type"] == "action"] == ["revenue_by_month"]
    assert "".join(e["delta"] for e in events if e["type"] == "text") == "Revenue is on screen."

    first, second = fake.requests[0], fake.requests[1]
    assert first["model"] == "claude-haiku-5-5" and "thinking" not in first and "temperature" not in first
    assert "page: sales" in first["messages"][0]["content"][0]["text"]            # Rafik knows which page is open
    # the tool result sent back to the model is the real page data
    results = second["messages"][-1]["content"]
    assert [r["type"] for r in results] == ["tool_result", "tool_result"] and results[0]["tool_use_id"] == "toolu_1"
    assert "kpis" in json.loads(results[0]["content"])
    # reasoning blocks are replayed exactly as received, and the history only grows
    assert second["messages"][1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig-123"}
    assert second["messages"][:1] == first["messages"]

    run_chat(cid, "And payments?", fake, {"page": "payments", "lang": "fr", "filters": {}})
    third = fake.requests[2]
    assert third["messages"][:len(second["messages"])] == second["messages"]      # earlier turns untouched
    turns = agent.transcript(cid)["turns"]
    assert [t["role"] for t in turns] == ["user", "assistant", "user", "assistant"] and turns[1]["tools"][0]["ok"]
    assert (agent.settings.data_dir / "chats" / f"{cid}.json").exists()           # the conversation is remembered
    agent.reset(cid)
    assert agent.transcript(cid)["turns"] == []


def test_agent_survives_bad_tool_calls_and_refusals(client):
    cid = "test-conversation-2"
    fake = FakeClaude([
        ([use(1, "run_sql", {"query": "DELETE FROM FACT_SALES_STOCK"}), use(2, "query_data", {"dataset": "sales", "metrics": ["revenue_excl_vat"], "extra": 1})], "tool_use"),
        ([say("I cannot run free SQL.")], "end_turn"),
        ([say("partial")], "refusal"),
    ])
    events = run_chat(cid, "Delete the sales table", fake)
    assert [e["state"] for e in events if e["type"] == "tool" and e["state"] != "start"] == ["error", "error"]
    sent = fake.requests[1]["messages"][-1]["content"]
    assert all(r.get("is_error") for r in sent)                                   # the model is told it was refused
    before = json.loads(json.dumps(agent._load(cid)["messages"]))
    events = run_chat(cid, "Something refused", fake)
    assert [e["code"] for e in events if e["type"] == "error"] == ["refusal"]
    assert agent._load(cid)["messages"] == before                                 # a failed turn leaves no trace in the history
    agent.reset(cid)


def test_voice_mode_is_told_to_the_model_only_when_the_page_says_so():
    spoken = agent._context_text(agent._clean_context({"page": "sales", "lang": "fr", "voice": True}))
    typed = agent._context_text(agent._clean_context({"page": "sales", "lang": "fr", "voice": "yes please"}))
    assert "voice conversation: yes" in spoken and "voice conversation" not in typed
    assert "# Voice conversations" in agent.SYSTEM and "You are Rafik" in agent.SYSTEM


def test_without_a_key_rafi9_only_explains_the_setup(client, monkeypatch):
    monkeypatch.setattr(type(agent.settings), "api_key", property(lambda self: ""))
    assert [e["type"] for e in run_chat("test-conversation-3", "hello", None)] == ["setup"]


def test_a_conversation_saved_by_an_older_assistant_keeps_its_words_and_drops_its_reasoning(client):
    """Claude refuses reasoning blocks made under other instructions (it did, after the rename to Rafik)."""
    cid = "test-older-assistant"
    fake = FakeClaude([([think(), say("Revenue is 687,383.")], "end_turn"), ([say("Still 687,383.")], "end_turn"), ([say("Yes.")], "end_turn")])
    run_chat(cid, "What is the revenue?", fake)
    conv = agent._load(cid)
    assert any(b.get("type") == "thinking" for m in conv["messages"] if isinstance(m["content"], list) for b in m["content"])

    conv["built"] = "another-version"                      # as if the instructions had changed since
    run_chat(cid, "Say it again.", fake)
    sent = fake.requests[1]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[0]["content"] == "What is the revenue?" and sent[1]["content"] == "Revenue is 687,383."
    assert "thinking" not in json.dumps(sent)

    run_chat(cid, "Sure?", fake)                           # same version: nothing is touched any more
    assert fake.requests[2]["messages"][:3] == sent[:2] + [fake.requests[2]["messages"][2]]
    assert agent._load(cid)["built"] == agent._build()
