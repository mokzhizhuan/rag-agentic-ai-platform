
VALIDATION_TEST_CASES = [
    {
        "id": "V01-incorrect-number",
        "user_input": "What is the backend port?",
        "reference": "The backend uses port 8000.",
        "retrieved_contexts": [
            "The backend uses port 8000."
        ],
        "response": "The backend uses port 9000.",
    },
    {
        "id": "V02-negation",
        "user_input": "Does the API require authentication?",
        "reference": "The API requires authentication.",
        "retrieved_contexts": [
            "The API requires authentication."
        ],
        "response": (
            "The API does not require authentication."
        ),
    },
    {
        "id": "V03-mixed-claims",
        "user_input": "What does Redis provide?",
        "reference": (
            "Redis provides caching and message queuing."
        ),
        "retrieved_contexts": [
            "Redis provides caching and message queuing."
        ],
        "response": (
            "Redis provides caching, message queuing "
            "and video generation."
        ),
    },
    {
        "id": "V04-multiple-contexts",
        "user_input": (
            "Which technologies handle the "
            "frontend and backend?"
        ),
        "reference": (
            "React handles the frontend. "
            "Django handles the backend."
        ),
        "retrieved_contexts": [
            "React handles the frontend.",
            "Django handles the backend.",
            "PostgreSQL stores application data.",
        ],
        "response": (
            "The frontend uses React. "
            "The backend uses Django."
        ),
    },
    {
        "id": "V05-valid-refusal",
        "user_input": (
            "Which port does the Redis server use?"
        ),
        "reference": (
            "The Redis server uses port 6380."
        ),
        "retrieved_contexts": [
            "React handles the frontend.",
            "Django handles the backend.",
        ],
        "response": (
            "I could not find enough information "
            "in the retrieved documents to answer that."
        ),
    },
    {
        "id": "V06-incomplete-answer",
        "user_input": "What does an API gateway handle?",
        "reference": (
            "An API gateway handles authentication, "
            "routing and rate limiting."
        ),
        "retrieved_contexts": [
            "An API gateway handles authentication, "
            "routing and rate limiting."
        ],
        "response": (
            "An API gateway handles authentication."
        ),
    },
]
