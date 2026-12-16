
APPLICATION_TEST_CASES = [
    {
        "id": "R01-framework-comparison",
        "question": (
            "According to SECTION 2 - AI Frameworks, "
            "what is the difference between LangChain "
            "and LangGraph?"
        ),
        "reference": (
            "LangChain provides model integration, "
            "prompt templates, document retrieval "
            "and text splitting. LangGraph provides "
            "stateful agent workflows and "
            "conditional routing."
        ),
        "answerable": True,
    },
    {
        "id": "R02-keycloak",
        "question": (
            "According to SECTION 1, "
            "what does Keycloak provide?"
        ),
        "reference": (
            "Keycloak provides user authentication "
            "and single sign-on."
        ),
        "answerable": True,
    },
    {
        "id": "R03-django-jwt",
        "question": (
            "What does Django validate before "
            "allowing API access?"
        ),
        "reference": (
            "Django validates JWT access tokens "
            "before allowing API access."
        ),
        "answerable": True,
    },
    {
        "id": "R04-database",
        "question": (
            "According to SECTION 3, what are "
            "the roles of PostgreSQL and pgvector?"
        ),
        "reference": (
            "PostgreSQL stores application data. "
            "pgvector provides vector similarity search."
        ),
        "answerable": True,
    },
    {
        "id": "R05-embeddings",
        "question": (
            "Which model does Ollama use to "
            "generate local embeddings?"
        ),
        "reference": (
            "Ollama generates local embeddings "
            "using nomic-embed-text."
        ),
        "answerable": True,
    },
    {
        "id": "R06-secret-management",
        "question": (
            "According to SECTION 4, how is "
            "the OpenAI API key protected?"
        ),
        "reference": (
            "Docker Secrets protects the OpenAI "
            "API key from frontend exposure."
        ),
        "answerable": True,
    },
    {
        "id": "R07-langchain",
        "question": (
            "What capabilities does LangChain "
            "provide according to the document?"
        ),
        "reference": (
            "LangChain provides model integration, "
            "prompt templates, document retrieval "
            "and text splitting."
        ),
        "answerable": True,
    },
    {
        "id": "R08-langgraph",
        "question": (
            "What capabilities does LangGraph "
            "provide according to the document?"
        ),
        "reference": (
            "LangGraph provides stateful agent "
            "workflows and conditional routing."
        ),
        "answerable": True,
    },
    {
        "id": "R09-unanswerable",
        "question": (
            "According to the AI Framework "
            "Architecture document, what is the "
            "maximum number of concurrent API users?"
        ),
        "reference": (
            "The AI Framework Architecture document "
            "does not specify the maximum number "
            "of concurrent API users."
        ),
        "answerable": False,
    },
]
APPLICATION_TEST_CASES.append({
    "id": "R10-textnode",
    "question": (
        "What does TextNode store in LlamaIndex?"
    ),
    "reference": (
        "TextNode stores text and associated metadata."
    ),
    "answerable": True,
})
