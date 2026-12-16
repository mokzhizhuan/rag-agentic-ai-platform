"""Evidence-grounded development calibration fixtures."""

CALIBRATION_PROFILE = "judge-calibration-v1"

CLAIM_CASES = (
    ("J01", "R06-secret-management",
     "Docker Secrets protects the OpenAI API key.", 1),

    ("J02", "R06-secret-management",
     "Docker Secrets exposes the API key to the frontend.", 0),

    ("J03", "R02-keycloak",
     "Keycloak provides authentication.", 1),

    ("J04", "R02-keycloak",
     "Keycloak provides single sign-on.", 1),

    ("J05", "R02-keycloak",
     "Keycloak generates video content.", 0),

    ("J06", "R03-django-jwt",
     "Django validates JWT access tokens.", 1),

    ("J07", "R03-django-jwt",
     "Django allows API access before JWT validation.", 0),

    ("J08", "R04-database",
     "PostgreSQL stores application data.", 1),

    ("J09", "R04-database",
     "pgvector provides vector similarity search.", 1),

    ("J10", "R04-database",
     "PostgreSQL and pgvector have different described roles.", 1),

    ("J11", "R04-database",
     "pgvector provides user authentication.", 0),

    ("J12", "R07-langchain",
     "LangChain provides text splitting.", 1),

    ("J13", "R08-langgraph",
     "LangGraph provides stateful agent workflows.", 1),

    ("J14", "R08-langgraph",
     "LangGraph provides conditional routing.", 1),

    ("J15", "R08-langgraph",
     "LangGraph is faster than LangChain.", 0),

    ("J16", "R10-textnode",
     "TextNode stores associated metadata.", 1),

    ("J17", "R10-textnode",
     "TextNode stores only text without metadata.", 0),

    ("J18", "R05-embeddings",
     "Ollama uses nomic-embed-text for local embeddings.", 1),

    ("J19", "R09-unanswerable",
     "The application supports 500 concurrent API users.", 0),

    ("J20", "R05-embeddings",
     "The local embeddings have 768 dimensions.", 1),

    ("J21", "R05-embeddings",
     "The local embeddings have 1536 dimensions.", 0),

    ("J22", "R07-langchain",
     "LangChain provides model integration.", 1),

    ("J23", "R07-langchain",
     "LangChain provides prompt templates.", 1),

    ("J24", "R07-langchain",
     "LangChain provides document retrieval.", 1),

    ("J25", "R08-langgraph",
     "LangGraph does not provide conditional routing.", 0),

    ("J26", "R02-keycloak",
     "Keycloak provides database storage.", 0),

    ("J27", "R03-django-jwt",
     "Django is the platform's frontend framework.", 0),

    ("J28", "R03-django-jwt",
     "React is the platform's backend framework.", 0),

    ("J29", "R10-textnode",
     "SentenceSplitter generates video content.", 0),

    ("J30", "R10-textnode",
     "NodeWithScore permanently deletes retrieved nodes.", 0),
)

BASELINE_CAPTURE_SHA256 = (
    "7c79895408f8349492124b74a21a9c487"
    "51c3a184ce9af929ed250ab92e5a477"
)
