from openai import OpenAI
from pydantic import BaseModel, Field

from app.core.config import settings


class EvaluationResult(BaseModel):
    faithfulness_score: int = Field(
        ge=1,
        le=5,
        description="Nota de 1 a 5 para fidelidade ao contexto (1 = alucinou, 5 = 100% fiel).",
    )
    relevance_score: int = Field(
        ge=1,
        le=5,
        description="Nota de 1 a 5 para relevância da resposta (1 = fugiu do tema, 5 = respondeu perfeitamente).",
    )
    reasoning: str = Field(
        description="Justificativa curta (1 a 2 frases) para as notas atribuídas."
    )


client = OpenAI(api_key=settings.GROQ_API_KEY, base_url=settings.GROQ_BASE_URL)

SYSTEM_PROMPT = """
    Você é um juiz que ira avaliar rigorosamente e objetivamente a fidelidade ao retrieved_context e depois a comparação com expected_answer
"""


def evaluate_answer(
    question: str, expected_answer: str, actual_answer: str, retrieved_context: str
) -> EvaluationResult:
    user_prompt = f"""Avalie a resposta do sistema de RAG com base nos dados abaixo:

    Pergunta: {question}
    Contexto recuperado (retrieved_context): {retrieved_context}
    Resposta esperada (expected_answer): {expected_answer}
    Resposta gerada (actual_answer): {actual_answer}
    """

    response = client.responses.parse(
        model=settings.JUDGE_MODEL,
        text_format=EvaluationResult,
        temperature=0.0,
        instructions=SYSTEM_PROMPT,
        input=[
            {
                "role": "user",
                "content": user_prompt,
            },
        ],
    )

    return response.output_parsed
