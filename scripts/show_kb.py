"""Task 2.4 check: load the KB and print a summary.

Run from the project root:
    python -m scripts.show_kb
"""
from kb.connection import get_driver
from kb.loader import load_kb, validate


def main():
    driver = get_driver()
    snap = load_kb(driver)
    driver.close()

    print("Knowledge snapshot loaded\n")
    for name, total in snap.summary().items():
        print(f"    {name:<18} {total}")

    print("\nFirst 5 rules in firing order:")
    for rule in snap.detection_rules[:5]:
        print(f"    [{rule.rule_id}] salience {rule.salience}  requires {list(rule.requires)}")

    print("\nAttack chain coverage (category -> techniques -> tactics):")
    for category in snap.categories:
        techniques = snap.exploits.get(category, [])
        tactics = sorted({ta for t in techniques for ta in snap.tactics.get(t, [])})
        print(f"    {category}: {len(techniques)} techniques, tactics {tactics}")

    problems = validate(snap)
    print("\nValidation:", "PASS" if not problems else "WARNINGS")
    for problem in problems:
        print(f"    {problem}")

    print(f"\nKB fingerprint: {snap.fingerprint()}")


if __name__ == "__main__":
    main()
