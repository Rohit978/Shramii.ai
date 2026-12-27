import json
import os
import re
from functools import lru_cache
from threading import Lock
from typing import Literal

from langchain_core.documents import Document
from langchain_core.language_models.llms import LLM
from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

from .rules import FAULT, hindi, parse_fields
from .store import ROOT

Slot = Literal["09:00", "11:00", "14:00", "16:00"]


class Details(BaseModel):
    problem: str | None = None
    landmark: str | None = None
    slot: Slot | None = None


FAQ = [
    Document(page_content=row["answer"], metadata=row)
    for row in json.loads((ROOT / "data/faq.json").read_text(encoding="utf-8"))
]
lock = Lock()


def is_question(text):
    q = " ".join(text.lower().split())
    return bool(re.search(
        r"\?|how much|what is|कितना|कितने|price|charge|cost|कितनी|fee|भुगतान|शुल्क|खर्च", q
    )) or any(key in q for doc in FAQ for key in doc.metadata["keys"])


def retrieve(question):
    q = " ".join(question.lower().split())
    if re.search(
        r"repair (cost|price|charges?)|total cost|मरम्मत का खर्च|parts? (cost|price)", q
    ):
        return []
    return [doc for doc in FAQ if any(k in q for k in doc.metadata["keys"])]


def answer(data):
    docs = data["docs"]
    if len(docs) != 1:
        return None
    doc = docs[0]
    fact = doc.metadata["hi"] if hindi(data["question"]) else doc.page_content
    path = os.getenv("MODEL_PATH")
    if path:
        # The model may quote a sentence or the whole entry. A generated price
        # that isn't in the retrieved text never reaches the customer.
        prompt = PromptTemplate.from_template(
            "Use the service guide to answer the question. Copy a complete answer "
            'from the guide. Use JSON with key "answer". Guide: {fact} Question: {question}'
        )
        chain = (
            prompt
            | LocalModel(path=path, schema_type="quote")
            | PydanticOutputParser(pydantic_object=Quote)
        )
        quote = chain.invoke(
            {"fact": fact, "question": data["question"]}
        ).answer.strip()
        first = re.split(r"(?<=[.।])\s+", fact)[0]
        if quote == first or quote == fact:
            fact = quote
    return dict(source=doc.metadata["id"], text=fact)


class Quote(BaseModel):
    answer: str


faq = (
    RunnableLambda(lambda q: {"question": q, "docs": retrieve(q)})
    | RunnableLambda(answer)
).with_config(run_name="service-guide")


@lru_cache(maxsize=1)
def engine(path):
    from llama_cpp import Llama

    return Llama(model_path=path, n_ctx=2048, n_threads=4, verbose=False, seed=42)


class LocalModel(LLM):
    path: str
    schema_type: str = "details"

    @property
    def _llm_type(self):
        return "llama.cpp"

    def _call(self, prompt, stop=None, run_manager=None, **kwargs):
        schema = Details.model_json_schema()
        if self.schema_type == "quote":
            schema = Quote.model_json_schema()
        with lock:
            result = engine(self.path).create_chat_completion(
                messages=[{"role": "user", "content": prompt}],
                temperature=0,
                max_tokens=130,
                response_format={"type": "json_object", "schema": schema},
            )
        return result["choices"][0]["message"]["content"]


@lru_cache
def model_chain(path):
    prompt = PromptTemplate.from_template(
        "Extract repair details from the customer's Hindi or English message. "
        "Copy the fault and landmark exactly. Use null for missing fields. "
        "Return JSON with problem, landmark, slot in 24h HH:MM. "
        "Example: AC leaks, near City Mall, 2 pm -> "
        '{{"problem":"AC leaks","landmark":"City Mall","slot":"14:00"}}\n'
        "Customer: {reply}"
    )
    return (
        prompt | LocalModel(path=path) | PydanticOutputParser(pydantic_object=Details)
    )


def extract(text):
    fields = parse_fields(text)
    problem = fields["problem"]
    landmark = fields["landmark"]
    lower = text.lower()
    path = os.getenv("MODEL_PATH")
    if path and (problem or landmark):
        parsed = model_chain(path).invoke({"reply": text})
        for field in ("problem", "landmark"):
            value = getattr(parsed, field)
            if not value or value.lower() not in lower or len(value.strip()) < 3:
                continue
            if (
                field == "problem"
                and problem
                and value.lower() in problem.lower()
                and re.search(FAULT, value, re.IGNORECASE)
            ):
                problem = value
            if (
                field == "landmark"
                and landmark
                and value.lower() in landmark.lower()
                and value != problem
            ):
                landmark = value
    return Details(problem=problem, landmark=landmark, slot=fields["slot"])
