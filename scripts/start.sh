#!/usr/bin/env bash
set -e

echo "================================================"
echo "  AcquiGraph — Full Stack Startup"
echo "================================================"

# 1. Start all services
echo ""
echo "[1/3] Starting Docker services..."
docker-compose up -d --build

# 2. Wait for Neo4j to be healthy
echo ""
echo "[2/3] Waiting for Neo4j to be ready..."
until docker-compose exec -T neo4j cypher-shell -u neo4j -p acquigraph123 "RETURN 1" \
    > /dev/null 2>&1; do
  printf "."
  sleep 3
done
echo " ready."

# 3. Run seed script inside the backend container
echo ""
echo "[3/3] Seeding sample data..."
docker-compose exec -T backend python seed.py

echo ""
echo "================================================"
echo "  AcquiGraph is ready!"
echo ""
echo "  App         →  http://localhost:5173"
echo "  API docs    →  http://localhost:8000/docs"
echo "  Neo4j       →  http://localhost:7474"
echo "              →  neo4j / acquigraph123"
echo "================================================"
