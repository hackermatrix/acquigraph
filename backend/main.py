from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import BACKEND_PORT
from database import db
from routes import edges, edgar, graph, nodes, projects, risk


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Initialize Neo4j driver on startup; close it on shutdown."""
    db.connect()
    yield
    db.close()


app = FastAPI(
    title="AcquiGraph API",
    description=(
        "Graph-based M&A attack surface visualization. "
        "Maps parent company → acquisition → inherited asset relationships "
        "with risk scoring at every node."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(graph.router)
app.include_router(nodes.router)
app.include_router(edges.router)
app.include_router(risk.router)
app.include_router(edgar.router)
app.include_router(projects.router)


@app.get("/api/health", tags=["health"])
def health_check():
    """Check API liveness and Neo4j connectivity."""
    neo4j_ok = db.verify_connectivity()
    status = "ok" if neo4j_ok else "degraded"
    return {
        "status": status,
        "neo4j": "connected" if neo4j_ok else "unreachable",
    }
