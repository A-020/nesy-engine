"""Task 2.2 check: validate the detection rules from Python.

This repeats the Neo4j Browser checks, so they can run in tests later.
Run from the project root:
    python -m scripts.validate_rules
"""
from kb.connection import get_driver, run_query

INCOMPLETE_RULES = """
MATCH (r:Rule)
WHERE NOT (r)-[:REQUIRES]->() OR NOT (r)-[:CONCLUDES]->()
RETURN r.rule_id AS rule_id
ORDER BY rule_id
"""

RULES_PER_CATEGORY = """
MATCH (c:OWASPCategory)
OPTIONAL MATCH (r:Rule)-[:CONCLUDES]->(c)
RETURN c.id AS category, count(r) AS rules
ORDER BY category
"""


def main():
    driver = get_driver()

    incomplete = run_query(driver, INCOMPLETE_RULES)
    if incomplete:
        print("FAIL: incomplete rules found")
        for row in incomplete:
            print(f"    {row['rule_id']}")
    else:
        print("PASS: every rule has conditions and a conclusion")

    print("\nRules per OWASP category:")
    empty = []
    for row in run_query(driver, RULES_PER_CATEGORY):
        print(f"    {row['category']:<10} {row['rules']}")
        if row["rules"] == 0:
            empty.append(row["category"])

    if empty:
        print(f"\nWARNING: no rules for {', '.join(empty)}")

    driver.close()


if __name__ == "__main__":
    main()
