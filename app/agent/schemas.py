from pydantic import BaseModel, Field


class Citacao(BaseModel):
    doc_id: str
    page_number: int


class AgentAnswer(BaseModel):
    answer: str
    citations: list[Citacao]
    found_in_docs: bool = Field(
        description="Deve ser falso caso o trecho recuperado não respondam a pergunta"
    )


class AgentRunResult(AgentAnswer):
    retrieved_context: str = ""
    trace_id: str = ""


class CritiqueResult(BaseModel):
    approved: bool
    feedback: str = Field(
        description="Texto explicando o que faltou ou o que parece inventado"
    )


class Resposta(BaseModel):
    resposta: str
    citations: list[Citacao]


class RouteDecision(BaseModel):
    needs_retrieval: bool = Field(
        description="True se precisar consultar o banco de dados"
    )
    search_query: str = Field(
        description="Reescrever a pergunta do usuário em uma query mais limpa para a busca híbrida, caso seja necessário consultar o banco de dados"
    )
    direct_answer: str | None = Field(
        default=None,
        description="Resposta direta ao usuário, apenas se needs_retrieval=False",
    )


class QuestionBody(BaseModel):
    question: str
