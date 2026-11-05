// =============================================================
// Task 2.2: Detection Rules (Type 1)
// Run each block in order in Neo4j Browser.
// =============================================================


// -------------------------------------------------------------
// Block 1: Remove the incomplete A03-R2 rule from the preview
// -------------------------------------------------------------
MATCH (r:Rule {rule_id: 'A03-R2'})
WHERE NOT (r)-[:REQUIRES]->()
DETACH DELETE r;


// -------------------------------------------------------------
// Block 2: Rule IDs must be unique (safe to run again)
// -------------------------------------------------------------
CREATE CONSTRAINT rule_id_unique IF NOT EXISTS
FOR (r:Rule) REQUIRE r.rule_id IS UNIQUE;


// -------------------------------------------------------------
// Block 3: Single-indicator rules (A01-R1, A01-R2 ...)
// One rule per existing HAS_INDICATOR edge.
// Sorted by indicator text, so the numbering never changes.
// -------------------------------------------------------------
MATCH (c:OWASPCategory)-[:HAS_INDICATOR]->(i:Indicator)
WITH c, i
ORDER BY c.id, i.text
WITH c, collect(i) AS indicators
UNWIND range(0, size(indicators) - 1) AS idx
WITH c, indicators[idx] AS i,
     split(c.id, ':')[0] + '-R' + toString(idx + 1) AS rid
MERGE (r:Rule {rule_id: rid})
SET r.name = 'Indicator "' + i.text + '" suggests ' + c.name,
    r.rule_type = 'DETECTION',
    r.match_mode = 'ALL',
    r.salience = 100,
    r.source = 'OWASP Top 10 2021'
MERGE (r)-[:REQUIRES]->(i)
MERGE (r)-[:CONCLUDES]->(c);


// -------------------------------------------------------------
// Block 4: Combined rules template (A03-C1 ...)
// The rule is created ONLY if every indicator is found.
// If one text does not match, nothing is created.
// Replace the indicator texts after checking Block 6 output.
// Higher salience (200) means combined rules fire first.
// -------------------------------------------------------------
WITH 'A03-C1' AS rid,
     'A03:2021' AS cid,
     ['raw sql', 'no parameterised query'] AS required,
     'Raw SQL without parameterised queries confirms injection' AS rname
MATCH (c:OWASPCategory {id: cid})
MATCH (i:Indicator) WHERE i.text IN required
WITH rid, rname, c, required, collect(i) AS found
WHERE size(found) = size(required)
MERGE (r:Rule {rule_id: rid})
SET r.name = rname,
    r.rule_type = 'DETECTION',
    r.match_mode = 'ALL',
    r.salience = 200,
    r.source = 'OWASP Top 10 2021'
MERGE (r)-[:CONCLUDES]->(c)
WITH r, found
UNWIND found AS i
MERGE (r)-[:REQUIRES]->(i)
RETURN r.rule_id AS created, size(found) AS conditions;


// -------------------------------------------------------------
// Block 5: Validation. Must return NO rows.
// -------------------------------------------------------------
MATCH (r:Rule)
WHERE NOT (r)-[:REQUIRES]->() OR NOT (r)-[:CONCLUDES]->()
RETURN r.rule_id AS incomplete_rule;


// -------------------------------------------------------------
// Block 6: Full rule listing. Export this as CSV.
// -------------------------------------------------------------
MATCH (r:Rule)-[:CONCLUDES]->(c:OWASPCategory)
MATCH (r)-[:REQUIRES]->(i:Indicator)
RETURN c.id AS category,
       r.rule_id AS rule,
       r.salience AS salience,
       collect(i.text) AS indicators
ORDER BY category, rule;
