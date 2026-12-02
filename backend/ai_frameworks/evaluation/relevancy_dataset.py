
QUESTION = "What does Keycloak provide?"


RELEVANCY_TEST_CASES = [

    {
        "id": "A01-direct-answer",

        "user_input": QUESTION,

        "response": (
            "Keycloak provides authentication "
            "and single sign-on."
        ),

        "expected_behavior": "high_relevance",
    },

    {
        "id": "A02-paraphrase",

        "user_input": QUESTION,

        "response": (
            "Keycloak enables users to authenticate "
            "and access multiple applications "
            "through a single sign-on process."
        ),

        "expected_behavior": "high_relevance",
    },

    {
        "id": "A03-unrelated-answer",

        "user_input": QUESTION,

        "response": (
            "Chocolate cakes are made using "
            "flour, sugar, eggs and cocoa powder."
        ),

        "expected_behavior": "lower_relevance",
    },

    {
        "id": "A04-mixed-relevance",

        "user_input": QUESTION,

        "response": (
            "Keycloak provides authentication "
            "and single sign-on. "
            "PostgreSQL stores relational data. "
            "Chocolate cakes contain cocoa powder."
        ),

        "expected_behavior": "possible_penalty",
    },

    {
        "id": "A05-false-refusal",

        "user_input": QUESTION,

        "response": (
            "I could not find enough information "
            "in your uploaded documents to answer that."
        ),

        "expected_behavior": "noncommittal_penalty",
    },

    {
        "id": "A06-incorrect-but-relevant",

        "user_input": QUESTION,

        "response": (
            "Keycloak provides vector embeddings "
            "and image generation."
        ),

        "expected_behavior": "may_remain_relevant",
    },

    {
        "id": "A07-incomplete-answer",

        "user_input": QUESTION,

        "response": (
            "Keycloak provides authentication."
        ),

        "expected_behavior": "may_remain_relevant",
    },
]
