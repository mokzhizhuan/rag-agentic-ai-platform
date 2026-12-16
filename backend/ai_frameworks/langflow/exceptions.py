class LangflowError(Exception):
    """Base Langflow integration error."""


class LangflowConfigurationError(LangflowError):
    """Missing or invalid configuration."""


class LangflowDisabledError(LangflowError):
    """Langflow integration is disabled."""


class LangflowAuthenticationError(LangflowError):
    """Langflow rejected the backend credential."""


class LangflowConnectionError(LangflowError):
    """Unable to communicate with Langflow."""


class LangflowTimeoutError(LangflowError):
    """Langflow execution exceeded its timeout."""


class LangflowResponseError(LangflowError):
    """Langflow returned an invalid response."""