"""Task 2.1 check: confirm the environment is ready for the engine.

Run from the project root:
    python -m scripts.check_env
"""
import sys

from kb.connection import NEO4J_DATABASE, get_driver, run_query


def check_python():
    version = sys.version_info
    print(f"[1] Python {version.major}.{version.minor}.{version.micro}")
    if (version.major, version.minor) != (3, 9):
        print("    WARNING: Experta 1.9.4 needs Python 3.9.")
        return False
    print("    OK")
    return True


def check_experta():
    try:
        from experta import KnowledgeEngine  # noqa: F401
        print("[2] Experta import OK")
        return True
    except Exception as error:
        print(f"[2] Experta import FAILED: {error}")
        return False


def check_neo4j():
    try:
        driver = get_driver()
    except Exception as error:
        print(f"[3] Neo4j connection FAILED: {error}")
        return False

    print(f"[3] Neo4j connected to database '{NEO4J_DATABASE}'")
    counts = run_query(
        driver,
        """
        MATCH (n)
        UNWIND labels(n) AS label
        RETURN label, count(*) AS total
        ORDER BY label
        """,
    )
    for row in counts:
        print(f"    {row['label']:<16} {row['total']}")
    driver.close()
    return True


if __name__ == "__main__":
    results = [check_python(), check_experta(), check_neo4j()]
    print("\nAll checks passed." if all(results) else "\nSome checks failed.")
