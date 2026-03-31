from contextlib import contextmanager
from typing import Generator

from neo4j import GraphDatabase, Driver, Session
from neo4j.exceptions import AuthError, ServiceUnavailable

from config import NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD


class Neo4jManager:
    """Manages the Neo4j driver singleton and session lifecycle."""

    def __init__(self) -> None:
        self._driver: Driver | None = None

    def connect(self) -> None:
        """Initialize the driver. Call once at application startup."""
        try:
            self._driver = GraphDatabase.driver(
                NEO4J_URI,
                auth=(NEO4J_USER, NEO4J_PASSWORD),
            )
        except AuthError as e:
            raise RuntimeError(
                f"Neo4j authentication failed — check NEO4J_USER / NEO4J_PASSWORD: {e}"
            ) from e
        except ServiceUnavailable as e:
            raise RuntimeError(
                f"Neo4j is unreachable at {NEO4J_URI} — is the container running? {e}"
            ) from e

    def verify_connectivity(self) -> bool:
        """Return True if the database is reachable, False otherwise."""
        if self._driver is None:
            return False
        try:
            self._driver.verify_connectivity()
            return True
        except (ServiceUnavailable, AuthError):
            return False

    @contextmanager
    def get_session(self) -> Generator[Session, None, None]:
        """Yield a Neo4j session. Handles missing driver gracefully."""
        if self._driver is None:
            raise RuntimeError(
                "Neo4j driver is not initialised — call connect() first."
            )
        session = self._driver.session()
        try:
            yield session
        finally:
            session.close()

    def close(self) -> None:
        """Close the driver and release all connections."""
        if self._driver is not None:
            self._driver.close()
            self._driver = None


# Module-level singleton used across the application
db = Neo4jManager()
