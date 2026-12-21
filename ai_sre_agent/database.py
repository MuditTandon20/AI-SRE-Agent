from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from psycopg_pool import ConnectionPool

from ai_sre_agent.config import Settings


@dataclass(frozen=True)
class Scope:
    """The workspace one request or job acts for. read_only covers the public demo."""

    workspace_id: int
    read_only: bool = False


_scope: ContextVar[Scope | None] = ContextVar("workspace_scope", default=None)


def current_scope() -> Scope | None:
    return _scope.get()


def current_workspace() -> int | None:
    scope = _scope.get()
    return scope.workspace_id if scope else None


@contextmanager
def workspace_scope(workspace_id: int, *, read_only: bool = False):
    token = _scope.set(Scope(int(workspace_id), read_only))
    try:
        yield
    finally:
        _scope.reset(token)


class ScopedPool:
    """Connection pool that names the current workspace in each transaction.

    PostgreSQL row-level security reads app.workspace_id, so a query that forgets its
    workspace filter still sees only that workspace's rows. The setting is local to the
    transaction and cannot carry over to the next borrower of the connection. Outside a
    scope nothing is set: single-installation logins are unaffected, and hosted logins see
    nothing at all.
    """

    def __init__(self, pool: ConnectionPool):
        self._pool = pool

    def __getattr__(self, name):
        return getattr(self._pool, name)

    def __enter__(self):
        self._pool.__enter__()
        return self

    def __exit__(self, *exc):
        return self._pool.__exit__(*exc)

    @contextmanager
    def connection(self, timeout: float | None = None):
        with self._pool.connection(timeout=timeout) as conn:
            scope = _scope.get()
            if scope is not None:
                conn.execute(
                    "SELECT set_config('app.workspace_id', %s, true)", (str(scope.workspace_id),)
                )
                if scope.read_only:
                    conn.execute("SET TRANSACTION READ ONLY")
            yield conn


def create_pool(settings: Settings) -> ScopedPool:
    return ScopedPool(
        ConnectionPool(
            kwargs=settings.connection_kwargs(),
            min_size=1,
            max_size=5,
            timeout=settings.database_timeout_seconds,
            check=ConnectionPool.check_connection,
            open=False,
        )
    )
