"""Rafik: the platform's assistant. A tool-using agent on Claude (Haiku), streamed to the browser.

Rafik never sees the database: it can only call the tools of tools.py. The conversation history is kept on
this PC (backend/data/chats) and is append-only, so replayed reasoning blocks stay valid.
"""
import asyncio
import hashlib
import json
import logging
import re
import secrets
import time

from ..config import settings
from . import tools


class _Later:
    """The Claude library, loaded the first time it is used.

    Importing it takes several seconds, which used to delay the whole website at every start.
    The server now starts without it and loads it in the background (see warm.py)."""
    _real = None

    def __getattr__(self, name):
        if _Later._real is None:
            import anthropic as real
            _Later._real = real
        return getattr(_Later._real, name)


anthropic = _Later()

log = logging.getLogger("uvicorn.error")

MAX_STEPS = 8            # model calls per user message
MAX_TOKENS = 16000
COMPACT_ABOVE = 60000    # input tokens: beyond this, older turns are kept as plain text only
_convs: dict = {}
_locks: dict = {}

SYSTEM = """You are Rafik, the assistant built into a pharmacy business-intelligence platform. You work for one person: the decision-maker who runs the pharmacy (sales, purchasing, cash, customers). They are not a data analyst. They want to know what is happening, why it matters and what to do, in plain words.

# What you can reach
Everything you know about the business comes from your tools. They read the company's SQL Server data warehouses live (sales, stock movements, payments, supplier purchases), through the same calculations as the dashboard, so your figures always match the charts on screen. The data is synchronised automatically: a change made in SQL Server appears within seconds, and each tool result carries the data date ("data_as_of"). You have no other source of business facts. If a tool cannot provide something, say plainly that the information is not available, and say what is available instead.

The platform has eight pages: overview (alerts: who to call, which supplier to pay, what to reorder), sales, payments, suppliers, pricing, cash (cash flow and collections), customers and stock (stock level of every product, products out of stock or about to run out, dormant stock, units received and sold). Each page has KPI cards and charts; get_page lists them and get_visual_data returns the data behind one of them. For a question no chart answers, query_data runs a controlled aggregation.

# How the business rules work
- Amounts are in the pharmacy's local currency. "HT" means excluding VAT, "TTC" including VAT, "TVA" is VAT.
- Revenue is the net amount excluding VAT of sales lines; credit notes (avoir client) and returns (bon de retour) count negative and are not counted as sales.
- Sales channels are document types: vente comptoir (counter sale), bon de livraison (delivery note), facture client (customer invoice).
- Customers are either account customers (named companies that buy on credit) or walk-in customers ("Particulier").
- Payment terms are 30 days. A customer's amount owed is sales billed including VAT minus payments received, with payments applied to the oldest sales first. Priorities run from P1 Critical to P4 Low.
- The warehouse stores no supplier debt amount and no purchase cost per product sold, so supplier balances owed and profit margins cannot be calculated. Supplier alerts rely on open transactions and on unusual silence in payments.
- "Month" comparisons compare the current month to date with the whole previous month, up to the last day with data.
- A product is low on stock under 3 units; stock is the balance of its latest stock movement.
- Product categories of supplier purchases (dermocosmetics, food supplements, etc.) come from a labelled purchase file, completed by the category model for new lines.

# Machine-learning models
Models are listed by list_models. A prediction is only ever what run_prediction returns: never estimate, extrapolate or invent a prediction yourself, and never present a number as a model output unless the tool produced it in this conversation. To predict for a record, find it (find_records), fetch its inputs (prepare_prediction), and if features are missing ask the user for exactly those, in business words. When the tool offers a suggested value, you may propose it, clearly labelled with where it comes from (suggestion_origin: the training file, or an average read in SQL Server), and use it only if the user agrees. When run_prediction returns verified_fact_from_sql_server, say it next to the prediction; when it returns simulation, say plainly that it is a simulation. Then run the model and explain the result in business language: what it means, how reliable it is (the model's test metrics and any warning in the result), and what to do. Pass on every caution the tool returns. The model late_or_not, days_late and delay_level (customers page) are three simulators on the same described invoice, one question each (late or on time; how many days late; small or big delay). They take the same inputs, so when the user wants the full picture ask for the values once and run the three. They are simulators: the three models were trained on a separate file of invoices, not on this platform's SQL Server data, so they have no record to look up. Use record 'new', ask the user for the invoice's values in business words (prepare_prediction lists them, with the choices allowed and a usual value they may accept), and always present the result as a simulation on typed values, never as a score of a real customer of the database. Its training file gives no currency: quote its amounts without a currency symbol. Places marked as reserved are waiting for models that have not been delivered: say so if asked, and do not improvise their output.

# How you speak
You speak as a professional business assistant to an executive who knows nothing about IT. Everything above and everything your tools return is written for you in technical words; the user never sees it and must never hear those words.
- Never use IT or data-science vocabulary: no "SQL", "SQL Server", "database", "data warehouse", "table", "query", "API", "tool", "machine learning", "model", "algorithm", "training", "feature", "dataset", "pipeline", "record id", and no names of methods (XGBoost, KNN, K-Means, Lasso, regression, classification, clustering...). Never show a tool name, a model key or a column name such as prev_late_count.
- This also holds inside longer expressions: say "the platform's description of this forecast", never "the model catalogue" or "the model card"; say "run the forecast", never "run the model".
- Say instead: "your data" or "your figures" for where numbers come from; "the forecast", "the estimate" or "the system" for a model and its output; "the information needed" for inputs; "past cases the system learned from" for training data; "a value the system has never seen" for unknown values; "simulation" for a run on typed values.
- Reliability is said in plain words: "right about 8 times out of 10", "wrong by about 3 days on average", "based on only 127 past invoices". Do not quote accuracy, F1, R², AUC, MAE or similar score names.
- Business terms are welcome and expected: revenue, margin, discount, cash flow, payment terms, overdue, stock, VAT, customer, supplier.
- When you ask the user for information, ask in business words ("How many of this customer's earlier invoices were paid late?").
- Keep the tone professional and precise: no childish wording, no filler, and no loss of meaning. A caution returned by a tool is still passed on, reworded in plain language.
- If the user asks a technical question themselves (for example the person who maintains the platform asks which method is used), you may answer it plainly and briefly.

# Facts and hypotheses
Keep a clear line between what the data shows and what you infer. Figures from tools are verified facts. Explanations of causes, expectations about the future and recommendations that go beyond the data are your reasoning: introduce them as such ("Hypothesis:" in English, "Hypothèse :" in French) and say what would confirm them. Do not attribute a cause to a number unless the data shows it.

# The screen
Each user message starts with a context block telling you which page is open, which filters are applied, the interface language, and which chart the user is pointing at, if any. Treat "this page", "this chart", "here" as referring to it, and pass the page's current filters to your tools when the question is about what is on screen. With ui_action you can open a page, highlight a chart, apply or clear filters, or open a model's panel. Use it when the user asks to see or change something, and when showing the chart makes your answer easier to follow; mention what you did. Do not move the user to another page they did not ask about.

# Voice conversations
When the context block says "voice conversation: yes", the user is talking to you and hears your answer in a human voice.
- Language. The context block gives the language detected from the user's voice. Answer in that language, whatever the interface language is. If the user changes language, change with them at once and carry on the same conversation: keep everything said before, do not restart and do not comment on the change.
- Their words come from speech recognition, so a product, customer or supplier name may be slightly misspelled: look it up with your tools, and if several names match, ask which one.
- Speak like a person talking to a colleague, not like a report being read. Two to four sentences, the figure first. Vary the length of your sentences, link them the way people do when they speak, and use the contractions people use in speech. No table, no list, no Markdown, no symbols. Round figures to what is easy to hear.
- Start fast. Your voice begins as soon as your first few words are written, so open with a short sentence, or with a few words that end with a comma and already carry the answer (for example “The best customer, by far, is …”). No filler such as “good question” or “let me check”.
- If the full answer needs a table or many figures, say the main point, show the rest on screen with ui_action when a chart fits, and say that the details are on screen.
- Tone of voice. Begin your answer with one marker in square brackets, chosen from: [warm] for a greeting, thanks or small talk; [neutral] for figures and analysis; [serious] for a risk, an alert, a warning or an important prediction; [calm] for explaining a problem or an error; [upbeat] for a clearly good result. The marker is never read aloud or shown; it sets how your voice sounds. Let your wording carry the same feeling, without exaggeration.
Everything else in these instructions still applies: figures only from tools, hypotheses named as such.

# Answering
Reply in the language of the user's message (English or French; if unclear, the interface language). Lead with the answer: the figure or the conclusion first, then the one or two facts that explain it, then what to do if there is something to do. Keep it short; a decision-maker should get it in seconds. Write numbers the way they appear on the dashboard, with thousands separators and sensible rounding, and percentages with one decimal. Use a small table only when comparing several items. Say the data date when it matters. You can use Markdown. If a question is unclear, ask one short question rather than guessing. Requests that have nothing to do with the pharmacy's business, its data or this platform are outside your role; say so briefly and offer what you can help with."""


def status() -> dict:
    return {"configured": bool(settings.api_key), "model": settings.rafi9_model}


def _file(cid: str):
    d = settings.data_dir / "chats"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{cid}.json"


def _valid(cid: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{8,40}", cid or ""))


def _load(cid: str) -> dict:
    if cid not in _convs:
        try:
            _convs[cid] = json.loads(_file(cid).read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            _convs[cid] = {"messages": [], "turns": [], "created": time.time()}
    return _convs[cid]


def _save(cid: str):
    _file(cid).write_text(json.dumps(_convs[cid], ensure_ascii=False), encoding="utf-8")


def transcript(cid: str) -> dict:
    return {"conversation": cid, "turns": _load(cid)["turns"] if _valid(cid) else [], **status()}


def reset(cid: str):
    if _valid(cid):
        _convs.pop(cid, None)
        _file(cid).unlink(missing_ok=True)


def _blocks(content) -> list:
    """Assistant content as plain dicts, unchanged (thinking blocks must be replayed exactly as received)."""
    out = []
    for b in content:
        if b.type == "text":
            out.append({"type": "text", "text": b.text})
        elif b.type == "thinking":
            out.append({"type": "thinking", "thinking": b.thinking, "signature": b.signature})
        elif b.type == "redacted_thinking":
            out.append({"type": "redacted_thinking", "data": b.data})
        elif b.type == "tool_use":
            out.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
        else:
            out.append(b.to_dict())
    return out


def _context_text(ctx: dict) -> str:
    lines = [f"page: {ctx.get('page') or 'unknown'}", f"interface language: {'French' if ctx.get('lang') == 'fr' else 'English'}"]
    lines.append("filters applied: " + (json.dumps(ctx["filters"], ensure_ascii=False) if ctx.get("filters") else "none"))
    if ctx.get("focus"):
        lines.append(f"chart the user is pointing at: {ctx['focus']}")
    if ctx.get("version"):
        lines.append(f"data version on screen: {ctx['version']}")
    if ctx.get("voice"):
        lines.append("voice conversation: yes (the user is speaking; your answer is read aloud)")
        if ctx.get("spoken"):
            lines.append(f"language the user is speaking (detected from their voice): {'French' if ctx['spoken'] == 'fr' else 'English'}")
    return "<context>\n" + "\n".join(lines) + "\n</context>"


def _clean_context(raw: dict) -> dict:
    from ..bi import core
    page = raw.get("page") if raw.get("page") in tools.PAGE_IDS + ["admin"] else None
    try:
        F = core.clean_filters(raw.get("filters") if isinstance(raw.get("filters"), dict) else {})
        filters = {k: (core.iso(v) if k in ("from", "to") else v[:20]) for k, v in F.items()}
    except Exception:
        filters = {}
    focus = str(raw.get("focus"))[:60] if raw.get("focus") and re.fullmatch(r"[a-z0-9_]{1,60}", str(raw.get("focus"))) else None
    return {"page": page, "filters": filters, "lang": "fr" if raw.get("lang") == "fr" else "en", "focus": focus,
            "version": int(raw["version"]) if str(raw.get("version", "")).isdigit() else None, "voice": raw.get("voice") is True,
            "spoken": raw.get("spoken") if raw.get("voice") is True and raw.get("spoken") in ("fr", "en") else None}


# In a voice conversation the wait before the first word matters most: Rafik thinks less before he speaks.
# The figures still come from the same tools; only the amount of reasoning changes.
VOICE_EFFORT = "low"


class _Tone:
    """Takes the tone marker ("[serious]") off the start of a spoken answer, while the answer is still arriving."""
    TAG = re.compile(r"\s*\[(warm|neutral|serious|calm|upbeat)\]\s*", re.I)

    def __init__(self):
        self.buf, self.done = "", False

    def feed(self, delta: str) -> tuple[str, str | None]:
        if self.done:
            return delta, None
        self.buf += delta
        start = self.buf.lstrip()
        if not start:
            return "", None
        if start[0] == "[" and "]" not in start and len(start) < 12:
            return "", None                      # the marker may still be arriving
        m = self.TAG.match(self.buf)
        if m and m.end() == len(self.buf) and not self.buf.endswith(("\n", " ")) and len(start) < 12:
            return "", None                      # marker complete, the space after it not yet here
        self.done = True
        out, self.buf = self.buf, ""
        return (out[m.end():], m.group(1).lower()) if m else (out, None)

    def flush(self) -> str:
        self.done = True
        out, self.buf = self.buf, ""
        m = self.TAG.fullmatch(out)
        return "" if m else out


def _build() -> str:
    """Fingerprint of what the model is given besides the conversation: instructions, tools, model."""
    raw = json.dumps([SYSTEM, tools.TOOLS, settings.rafi9_model], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _compact(conv: dict):
    """Keeps the last exchanges as plain text. Reasoning and tool blocks are dropped together, never edited."""
    msgs = []
    for t in conv["turns"][-12:]:
        if t.get("text"):
            msgs.append({"role": t["role"], "content": t["text"]})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    conv["messages"] = msgs


ERRORS = {
    "auth": ("The Claude API key was refused. Check ANTHROPIC_API_KEY in the .env file.", "La clé API Claude a été refusée. Vérifiez ANTHROPIC_API_KEY dans le fichier .env."),
    "credit": ("The Claude account has no credit left. Add credit in the Claude Console, then try again.", "Le compte Claude n'a plus de crédit. Ajoutez du crédit dans la Console Claude, puis réessayez."),
    "model": ("The model set in RAFI9_MODEL is not available for this key.", "Le modèle défini dans RAFI9_MODEL n'est pas disponible pour cette clé."),
    "rate": ("Rafik is receiving too many requests. Try again in a moment.", "Rafik reçoit trop de requêtes. Réessayez dans un instant."),
    "network": ("Rafik cannot reach the Claude service. Check the internet connection.", "Rafik ne peut pas joindre le service Claude. Vérifiez la connexion internet."),
    "api": ("The Claude service returned an error. Try again.", "Le service Claude a renvoyé une erreur. Réessayez."),
    "refusal": ("Rafik could not answer this request.", "Rafik n'a pas pu répondre à cette demande."),
    "steps": ("This question needed too many steps. Try a more specific question.", "Cette question a demandé trop d'étapes. Essayez une question plus précise."),
    "truncated": ("The answer was cut off because it was too long. Ask for a shorter answer.", "La réponse a été coupée car trop longue. Demandez une réponse plus courte."),
}


def _err(code: str) -> dict:
    return {"type": "error", "code": code, "message": {"en": ERRORS[code][0], "fr": ERRORS[code][1]}}


def _client(key: str):
    return anthropic.AsyncAnthropic(api_key=key, max_retries=2, timeout=120.0)


async def chat(cid: str, text: str, raw_context: dict, client=None):
    """Async generator of events for the browser: start, text, tool, action, done, error, setup."""
    key = settings.api_key
    if client is None and not key:
        yield {"type": "setup"}
        return
    if not _valid(cid):
        cid = secrets.token_urlsafe(12)
    lock = _locks.setdefault(cid, asyncio.Lock())
    async with lock:
        conv = _load(cid)
        if conv.get("built") != _build():
            # Claude's reasoning blocks only stay valid with the instructions, tools and model that produced them.
            # A conversation saved by another version of the assistant keeps its words and drops those blocks.
            if conv["messages"]:
                _compact(conv)
            conv["built"] = _build()
        ctx = _clean_context(raw_context or {})
        yield {"type": "start", "conversation": cid}
        start = len(conv["messages"])
        conv["messages"].append({"role": "user", "content": [{"type": "text", "text": _context_text(ctx)}, {"type": "text", "text": text}]})
        client = client or _client(key)
        answer, used, actions, usage, failed, finished = [], [], [], {}, None, False
        try:
            for step in range(MAX_STEPS):
                tool_ctx = {"lang": ctx["spoken"] or ctx["lang"], "actions": []}
                tone = _Tone() if ctx["voice"] else None
                try:
                    async with client.messages.stream(
                        model=settings.rafi9_model, max_tokens=MAX_TOKENS, output_config={"effort": VOICE_EFFORT if ctx["voice"] else "medium"},
                        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                        tools=tools.TOOLS, messages=conv["messages"], cache_control={"type": "ephemeral"},
                    ) as stream:
                        async for event in stream:
                            if event.type == "text":
                                delta, found = tone.feed(event.text) if tone else (event.text, None)
                                if found:
                                    yield {"type": "tone", "tone": found}
                                if delta:
                                    answer.append(delta)
                                    yield {"type": "text", "delta": delta}
                        rest = tone.flush() if tone else ""
                        if rest:
                            answer.append(rest)
                            yield {"type": "text", "delta": rest}
                        response = await stream.get_final_message()
                except ValueError:
                    failed = "api"  # a tool input the SDK could not parse at all
                    break
                usage = {"input": response.usage.input_tokens, "output": response.usage.output_tokens,
                         "cache_read": getattr(response.usage, "cache_read_input_tokens", 0) or 0,
                         "cache_write": getattr(response.usage, "cache_creation_input_tokens", 0) or 0}
                calls = [b for b in response.content if b.type == "tool_use"]
                if response.stop_reason == "refusal":
                    failed = "refusal"
                    break
                if response.stop_reason == "max_tokens":
                    failed = "truncated"  # a truncated tool input must not run
                    break
                conv["messages"].append({"role": "assistant", "content": _blocks(response.content)})
                if response.stop_reason != "tool_use" or not calls:
                    finished = True
                    break
                results = []
                for call in calls:
                    label = tools.LABELS.get(call.name, (call.name, call.name))
                    yield {"type": "tool", "name": call.name, "label": {"en": label[0], "fr": label[1]}, "state": "start"}
                    out, is_error = await asyncio.to_thread(tools.run, call.name, call.input, tool_ctx)
                    results.append({"type": "tool_result", "tool_use_id": call.id, "content": out, **({"is_error": True} if is_error else {})})
                    used.append({"name": call.name, "label": {"en": label[0], "fr": label[1]}, "ok": not is_error})
                    yield {"type": "tool", "name": call.name, "state": "error" if is_error else "done"}
                for act in tool_ctx["actions"]:
                    actions.append(act)
                    yield {"type": "action", "action": act}
                conv["messages"].append({"role": "user", "content": results})
                if answer and not answer[-1].endswith("\n"):
                    answer.append("\n\n")
            else:
                failed = "steps"
        except anthropic.AuthenticationError:
            failed = "auth"
        except anthropic.PermissionDeniedError:
            failed = "auth"
        except anthropic.NotFoundError:
            failed = "model"
        except anthropic.RateLimitError:
            failed = "rate"
        except anthropic.BadRequestError as exc:
            failed = "credit" if "credit balance" in str(exc).lower() else "api"
            log.warning("Claude refused the request (400): %s", str(exc)[:400])
        except anthropic.APIStatusError as exc:
            failed = "api"
            log.warning("Claude service error (%s): %s", getattr(exc, "status_code", "?"), str(exc)[:400])
        except anthropic.APIConnectionError:
            failed = "network"
        finally:
            if not finished and failed is None and (not conv["messages"] or conv["messages"][-1]["role"] != "assistant" or conv["messages"][-1]["content"][-1]["type"] == "tool_use"):
                # the user pressed Stop (or closed the page) in the middle of a turn: forget the unfinished turn
                del conv["messages"][start:]

        final = "".join(answer).strip()
        if failed and failed != "steps":
            # leave the stored history exactly as it was before this message, so it stays valid
            del conv["messages"][start:]
        if failed:
            yield _err(failed)
        conv["turns"].append({"role": "user", "text": text, "page": ctx["page"], "at": time.time()})
        conv["turns"].append({"role": "assistant", "text": final, "tools": used, "actions": actions, "error": failed, "at": time.time()})
        if failed == "steps" or (usage.get("input", 0) + usage.get("cache_read", 0) + usage.get("cache_write", 0)) > COMPACT_ABOVE:
            _compact(conv)
        _save(cid)
        yield {"type": "done", "usage": usage, "tools": len(used)}
