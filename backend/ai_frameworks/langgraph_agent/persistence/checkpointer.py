
from contextlib import contextmanager

from django.conf import settings

from psycopg.conninfo import make_conninfo
from langgraph.checkpoint.postgres import PostgresSaver


def get_checkpoint_conninfo() -> str:
    """
    Build PostgreSQL connection information
    using existing Django database settings.
    """

    db = settings.DATABASES["default"]

    return make_conninfo(
        dbname=db["NAME"],
        user=db["USER"],
        password=db["PASSWORD"],
        host=db["HOST"] or "localhost",
        port=db["PORT"] or 5432,
        connect_timeout=10,
        application_name="langgraph-checkpointer",
    )


@contextmanager
def open_checkpointer():
    """
    Open a PostgreSQL-backed LangGraph checkpointer.

    The connection is closed automatically
    when the context manager exits.
    """

    conninfo = get_checkpoint_conninfo()

    with PostgresSaver.from_conn_string(
        conninfo
    ) as checkpointer:

        yield checkpointer


def setup_checkpoints():
    """
    Initialize LangGraph checkpoint tables.

    Run explicitly during environment setup.
    """

    with open_checkpointer() as checkpointer:

        checkpointer.setup()
