"""Exception types with messages an engineer (or an agent) can act on."""


class DependencyError(Exception):
    """A call to another ShopLite service failed: timeout, connection error or HTTP 5xx."""

    def __init__(self, dependency: str, reason: str, status_code: int | None = None) -> None:
        self.dependency = dependency
        self.reason = reason
        self.status_code = status_code
        super().__init__(f"{dependency} call failed: {reason}")


class PoolExhaustedError(Exception):
    """No free database connection became available in time."""


class InternalProcessingError(Exception):
    """Generic internal failure inside a service."""
