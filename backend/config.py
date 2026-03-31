from dotenv import load_dotenv
import os

load_dotenv()

NEO4J_URI: str = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER: str = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD: str = os.getenv("NEO4J_PASSWORD", "acquigraph123")
BACKEND_PORT: int = int(os.getenv("BACKEND_PORT", "8000"))
