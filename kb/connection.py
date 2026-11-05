"""Neo4j connection helper.

All other modules get the driver from here, so the connection
settings are defined in one place only.
"""
import os

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

NEO4J_URI = os.getenv("NEO4J_URI", "neo4j://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")
NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", "neo4j")


def get_driver():
    """Create a driver and confirm the database is reachable."""
    if not NEO4J_PASSWORD:
        raise RuntimeError("NEO4J_PASSWORD is missing. Check your .env file.")
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    driver.verify_connectivity()
    return driver


def run_query(driver, query, **params):
    """Run a read query and return the records as a list of dicts."""
    records, _, _ = driver.execute_query(
        query, params, database_=NEO4J_DATABASE
    )
    return [record.data() for record in records]
