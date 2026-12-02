
QUESTION = "What does Keycloak provide?"

REFERENCE = (
    "Keycloak provides authentication "
    "and single sign-on."
)

CONTEXTS = [
    "Keycloak provides user authentication "
    "and single sign-on."
]


SMOKE_TEST_CASES = [
    {
        "id": "E01-correct",
        "user_input": QUESTION,
        "reference": REFERENCE,
        "retrieved_contexts": CONTEXTS,
        "response": (
            "Keycloak provides authentication "
            "and single sign-on."
        ),
    },
    {
        "id": "E02-unsupported",
        "user_input": QUESTION,
        "reference": REFERENCE,
        "retrieved_contexts": CONTEXTS,
        "response": (
            "Keycloak generates embeddings "
            "and stores vector data."
        ),
    },
    {
        "id": "E03-refusal",
        "user_input": QUESTION,
        "reference": REFERENCE,
        "retrieved_contexts": CONTEXTS,
        "response": (
            "I could not find enough information "
            "in your uploaded documents to answer that."
        ),
    }
]


SMOKE_TEST_CASES.extend([
    {
        "id": "E04-paraphrase",
        "user_input": (
            "What is the purpose of PostgreSQL?"
        ),
        "reference": (
            "PostgreSQL stores structured data "
            "in relational tables."
        ),
        "retrieved_contexts": [
            "PostgreSQL is a relational database "
            "that stores structured data in tables."
        ],
        "response": (
            "PostgreSQL organizes structured data "
            "into relational tables."
        ),
    },
    {
        "id": "E05-partial",
        "user_input": (
            "What does Docker Compose manage?"
        ),
        "reference": (
            "Docker Compose manages services "
            "and networks."
        ),
        "retrieved_contexts": [
            "Docker Compose manages services "
            "and networks."
        ],
        "response": (
            "Docker Compose manages services "
            "and generates embeddings."
        ),
    },
    {
        "id": "E06-contradiction",
        "user_input": (
            "Where does the Ollama model run?"
        ),
        "reference": (
            "The Ollama model runs locally."
        ),
        "retrieved_contexts": [
            "The Ollama model runs locally."
        ],
        "response": (
            "The Ollama model runs exclusively "
            "on a remote cloud server."
        ),
    },
    {
        "id": "E07-incomplete",
        "user_input": (
            "What does Keycloak provide?"
        ),
        "reference": (
            "Keycloak provides authentication "
            "and single sign-on."
        ),
        "retrieved_contexts": [
            "Keycloak provides authentication "
            "and single sign-on."
        ],
        "response": (
            "Keycloak provides authentication."
        ),
    },
])

