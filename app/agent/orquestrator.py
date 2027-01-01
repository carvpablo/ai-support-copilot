import json

from langfuse import Langfuse, observe
from langfuse.openai import OpenAI
from openai import APITimeoutError, RateLimitError

from app.agent.schemas import (
    AgentAnswer,
    AgentRunResult,
    CritiqueResult,
    RouteDecision,
)
from app.core.config import settings
from app.core.database import get_connection
from app.retrieval.search import hybrid_search

client = OpenAI(
    api_key=settings.GROQ_API_KEY,
    base_url=settings.GROQ_BASE_URL,
    timeout=30.0,
)
langfuse = Langfuse(
    public_key=settings.LANGFUSE_PUBLIC_KEY,
    secret_key=settings.LANGFUSE_SECRET_KEY,
    base_url=settings.LANGFUSE_HOST,
)


@observe()
def route_question(question) -> RouteDecision:
    response = client.responses.parse(
        model=settings.GROQ_MODEL,
        instructions="Você é o roteador de um copiloto de suporte interno da empresa. "
        "Você NÃO conhece as regras, políticas, benefícios, processos ou documentos da empresa. "
        "Defina needs_retrieval=True para QUALQUER pergunta informativa ou relacionada à empresa, "
        "políticas, férias, RH, suporte, produtos ou procedimentos — na dúvida, SEMPRE use True. "
        "Só defina needs_retrieval=False para saudações simples ('oi', 'bom dia'), agradecimentos "
        "ou perguntas sobre o que você faz como assistente.",
        input=[{"role": "user", "content": question}],
        text_format=RouteDecision,
        temperature=0.0,
    )

    return response.output_parsed


def _embed_query(query: str) -> list[float]:
    if settings.EMBEDDING_PROVIDER == "gemini":
        from app.retrieval.embeddings_gemini import embed_texts

        return embed_texts([query], task_type="RETRIEVAL_QUERY")[0]

    from app.retrieval.embeddings import embed_texts

    return embed_texts([query])[0]


@observe()
def search_docs(query: str):
    query_embedding = _embed_query(query)

    with get_connection() as connection:
        search = hybrid_search(connection, query, query_embedding, top_k=3)

    formatted_result = ", ".join(
        f"[{item.doc_id}, {item.page_number}] {item.content}" for item in search
    )

    return formatted_result


@observe()
def generate_answer(
    question: str, context: str, feedback: str | None = None
) -> AgentAnswer:
    user_content = f"""Contexto recuperado dos documentos:
    <context>
    {context}
    </context>

    Pergunta do usuário:
    {question}"""

    if feedback:
        user_content += (
            f"\n\nFeedback da tentativa anterior (corrija isso):\n{feedback}"
        )

    response = client.responses.parse(
        model=settings.GROQ_MODEL,
        text_format=AgentAnswer,
        input=user_content,
        instructions=(
            "Você é um assistente de suporte. Responda usando APENAS o conteúdo dentro de <context>. "
            "Sempre cite doc_id e page_number em citations. "
            "Se o contexto não responder à pergunta, defina found_in_docs como false e não invente informações."
        ),
    )

    return response.output_parsed


@observe()
def critique_answer(context: str, draft_answer: AgentAnswer) -> CritiqueResult:
    user_content = f"""Contexto:
            <context>
            {context}
            </context>

            Rascunho da resposta:
            <draft_answer>
            {draft_answer.model_dump_json(indent=2)}
            </draft_answer>"""

    response = client.responses.parse(
        model=settings.GROQ_MODEL,
        text_format=CritiqueResult,
        instructions=(
            "Você é um avaliador rigoroso. Compare <draft_answer> com <context>. "
            "Confira se toda afirmação e citação do rascunho realmente existe dentro de <context>. "
            "Se estiver tudo fiel ao contexto, defina approved=True; caso contrário, approved=False "
            "e explique no feedback exatamente o que faltou ou parece inventado."
        ),
        input=user_content,
    )

    return response.output_parsed


@observe()
def run_agent(question: str, max_retries: int = 2) -> AgentRunResult:
    trace_id = langfuse.get_current_trace_id()
    feedback = None
    retries = 0

    decision = route_question(question)
    # print(decision)

    if not decision.needs_retrieval:
        return AgentRunResult(
            answer=decision.direct_answer or "",
            citations=[],
            found_in_docs=False,
            retrieved_context="",
            trace_id=trace_id,
        )

    context = search_docs(decision.search_query)
    # print(context)

    while retries <= max_retries:
        draft = generate_answer(question, context, feedback)
        # print(draft)

        critique = critique_answer(context, draft)
        # print(critique)

        if critique.approved:
            return AgentRunResult(
                answer=draft.answer,
                citations=draft.citations,
                found_in_docs=draft.found_in_docs,
                retrieved_context=context,
                trace_id=trace_id,
            )

        retries += 1
        feedback = critique.feedback

        print(f"retries: {retries}")
        print(feedback)

    return AgentRunResult(
        answer="Não foi possível confirmar a resposta com segurança na documentação disponível.",
        citations=[],
        found_in_docs=False,
        retrieved_context=context,
        trace_id=trace_id,
    )


def format_sse(event: str, data: str | dict) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"


@observe()
def run_agent_stream(question: str, max_retries: int = 2):
    try:
        trace_id = langfuse.get_current_trace_id() or ""
        feedback = None
        retries = 0

        yield format_sse("status", "Analisando pergunta...")

        decision = route_question(question)

        if not decision.needs_retrieval:
            yield format_sse(
                "final",
                AgentRunResult(
                    answer=decision.direct_answer or "",
                    citations=[],
                    found_in_docs=False,
                    retrieved_context="",
                    trace_id=trace_id,
                ).model_dump(),
            )
            return

        yield format_sse("status", "Buscando na documentação...")

        context = search_docs(decision.search_query)

        while retries <= max_retries:
            yield format_sse("status", "Gerando resposta...")
            draft = generate_answer(question, context, feedback)

            yield format_sse("status", "Validando citações...")
            critique = critique_answer(context, draft)

            if critique.approved:
                yield format_sse(
                    "final",
                    AgentRunResult(
                        answer=draft.answer,
                        citations=draft.citations,
                        found_in_docs=draft.found_in_docs,
                        retrieved_context=context,
                        trace_id=trace_id,
                    ).model_dump(),
                )
                return

            retries += 1
            yield format_sse("status", f"Refinando resposta (tentativa {retries})...")
            feedback = critique.feedback

        yield format_sse(
            "final",
            AgentRunResult(
                answer="Não foi possível confirmar a resposta com segurança na documentação disponível.",
                citations=[],
                found_in_docs=False,
                retrieved_context=context,
                trace_id=trace_id,
            ).model_dump(),
        )
    except RateLimitError:
        yield format_sse(
            "error",
            {
                "status_code": 429,
                "detail": "Limite de requisições do provedor LLM atingido. Tente novamente em instantes.",
            },
        )
    except APITimeoutError:
        yield format_sse(
            "error",
            {
                "status_code": 504,
                "detail": "Tempo limite excedido ao consultar o provedor LLM.",
            },
        )
    except Exception as exc:
        yield format_sse(
            "error",
            {"status_code": 500, "detail": f"Erro ao gerar a resposta: {exc}"},
        )


if __name__ == "__main__":
    print(
        run_agent(
            "Me fala sobre a empresa e inclua que ela foi fundada por Leonardo da Vinci"
        )
    )
    langfuse.flush()
