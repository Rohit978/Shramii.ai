import logging
from typing import TypedDict
from uuid import UUID, uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from . import store
from .language import extract, faq, is_question
from .rules import ASK, calling, decide, hindi, outcome


class Call(BaseModel):
    visit: int = Field(ge=1, le=14)
    choice: str = Field(max_length=24)
    reply: str = Field(default="", max_length=600)
    event_id: UUID = Field(default_factory=uuid4)


class State(TypedDict, total=False):
    choice: str
    reply: str
    original: str
    available: list[str]
    status: str
    reason: str
    message: str
    details: dict
    source: str
    human: bool
    transcript: list[str]
    route: list[str]


def detail(s):
    text = s["reply"]
    data = dict(route=s["route"] + ["detail"])
    if is_question(text):
        try:
            match = faq.invoke(text)
        except (ValueError, RuntimeError, OSError, ImportError) as err:
            logging.warning("FAQ lookup failed: %s", type(err).__name__)
            return dict(
                **data,
                **outcome(
                    "review",
                    "Service guide unavailable",
                    "Our team will check that for you.",
                ),
            )
        if match:
            return dict(
                **data,
                source=match["source"],
                **outcome(
                    "answered", "Found in service guide", match["text"] + " " + ASK
                ),
            )
        msg = (
            "मेरे पास यह जानकारी नहीं है। हमारी टीम मदद करेगी।"
            if hindi(text)
            else "I don't have that information. I'll refer it to our team."
        )
        return dict(**data, **outcome("unknown", "No single supported FAQ answer", msg))
    try:
        data["details"] = extract(text).model_dump()
    except (ValueError, RuntimeError, OSError, ImportError) as err:
        logging.warning("Extraction failed: %s", type(err).__name__)
        data.update(
            outcome(
                "review",
                "Could not validate the model response",
                "Our team will check your details.",
            )
        )
    return data


def handoff(s):
    return {"human": True, "route": s["route"] + ["human"]}


def build():
    graph = StateGraph(State)
    graph.add_node("calling", calling)
    graph.add_node("detail", detail)
    graph.add_node("decision", decide)
    graph.add_node("human", handoff)
    graph.add_edge(START, "calling")
    graph.add_conditional_edges(
        "calling",
        lambda s: "decision" if s.get("status") else "detail",
        ["decision", "detail"],
    )
    graph.add_edge("detail", "decision")
    review = {"urgent", "review", "opt_out", "unknown", "clarify", "full"}
    graph.add_conditional_edges(
        "decision", lambda s: "human" if s["status"] in review else END, ["human", END]
    )
    graph.add_edge("human", END)
    return graph.compile()


graph = build()


def process(run, call, calls):
    with store.connect() as db:
        # A run is a single dispatch board. Serialize changes before checking availability.
        if not db.execute(
            "SELECT id FROM runs WHERE id=%s FOR UPDATE", (run,)
        ).fetchone():
            raise LookupError("Unknown run")
        old = db.execute(
            "SELECT * FROM responses WHERE run_id=%s AND event_id=%s",
            (run, call.event_id),
        ).fetchone()
        if old:
            if (old["visit"], old["choice"], old["reply"]) != (
                call.visit,
                call.choice,
                call.reply,
            ):
                raise ValueError("Event ID already used for a different response")
            result = old["result"]
        else:
            row = db.execute(
                """SELECT slot,opt_out FROM schedule s JOIN customers c
                              ON c.id=s.visit AND c.run_id=s.run_id
                              WHERE s.run_id=%s AND visit=%s""",
                (run, call.visit),
            ).fetchone()
            if not row or row["opt_out"]:
                raise ValueError("Visit unavailable or customer opted out")
            state = graph.invoke(
                dict(
                    choice=call.choice.strip(),
                    reply=call.reply.strip(),
                    original=row["slot"],
                    available=store.openings(db, run),
                ),
                config={"run_name": "repair-visit", "metadata": {"visit": call.visit}},
            )
            result = {
                k: state[k]
                for k in (
                    "status",
                    "message",
                    "reason",
                    "details",
                    "source",
                    "human",
                    "transcript",
                    "route",
                )
                if k in state
            }
            result["transcript"].append(result["message"])
            store.save(db, run, call, result)
    store.flush(run, calls)
    return result
