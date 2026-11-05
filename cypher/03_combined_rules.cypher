// =============================================================
// Task 2.2 (Part 2): Combined Detection Rules
// Each rule needs ALL listed indicators to be present.
// Uses exact indicator texts and category IDs from the KB.
// A rule is created ONLY if every indicator is found.
// Safe to run more than once (MERGE).
// =============================================================


// -------------------------------------------------------------
// Block 1: Create the combined rules
// Expected result: 20 rows, each with conditions = 2
// -------------------------------------------------------------
UNWIND [
  {rule_id: 'A01-C1', category: 'A01', requires: ['missing access control', 'idor'],
   name: 'Missing access control with IDOR confirms broken access control'},
  {rule_id: 'A01-C2', category: 'A01', requires: ['bypass authorization', 'privilege escalation'],
   name: 'Authorization bypass with privilege escalation confirms broken access control'},

  {rule_id: 'A02-C1', category: 'A02', requires: ['http not https', 'plain text'],
   name: 'Plain text data over HTTP confirms cryptographic failure in transit'},
  {rule_id: 'A02-C2', category: 'A02', requires: ['no encryption', 'plain text'],
   name: 'Unencrypted plain text storage confirms cryptographic failure at rest'},

  {rule_id: 'A03-C1', category: 'A03', requires: ['raw sql query', 'no parameterized'],
   name: 'Raw SQL without parameterisation confirms injection'},
  {rule_id: 'A03-C2', category: 'A03', requires: ['unsanitised input', 'user input in query'],
   name: 'Unsanitised user input inside a query confirms injection'},

  {rule_id: 'A04-C1', category: 'A04', requires: ['no threat model', 'missing security requirement'],
   name: 'No threat model and no security requirements confirm insecure design'},

  {rule_id: 'A05-C1', category: 'A05', requires: ['verbose error', 'stack trace exposed'],
   name: 'Verbose errors exposing stack traces confirm misconfiguration'},
  {rule_id: 'A05-C2', category: 'A05', requires: ['debug mode', 'stack trace exposed'],
   name: 'Debug mode exposing stack traces confirms misconfiguration'},
  {rule_id: 'A05-C3', category: 'A05', requires: ['default credentials', 'open port'],
   name: 'Default credentials on an open port confirm misconfiguration'},

  {rule_id: 'A06-C1', category: 'A06', requires: ['outdated library', 'known cve'],
   name: 'Outdated library with a known CVE confirms vulnerable component'},
  {rule_id: 'A06-C2', category: 'A06', requires: ['unpatched', 'known cve'],
   name: 'Unpatched component with a known CVE confirms vulnerable component'},

  {rule_id: 'A07-C1', category: 'A07', requires: ['no rate limiting', 'brute force'],
   name: 'No rate limiting with brute force exposure confirms authentication failure'},
  {rule_id: 'A07-C2', category: 'A07', requires: ['weak password policy', 'no mfa'],
   name: 'Weak passwords without MFA confirm authentication failure'},

  {rule_id: 'A08-C1', category: 'A08', requires: ['unverified update', 'unsigned code'],
   name: 'Unverified updates with unsigned code confirm integrity failure'},

  {rule_id: 'A09-C1', category: 'A09', requires: ['no logging', 'no monitoring'],
   name: 'No logging and no monitoring confirm logging failure'},
  {rule_id: 'A09-C2', category: 'A09', requires: ['no monitoring', 'no alerting'],
   name: 'No monitoring and no alerting confirm logging failure'},

  {rule_id: 'A10-C1', category: 'A10', requires: ['unvalidated url', 'server fetches user url'],
   name: 'Server fetching an unvalidated user URL confirms SSRF'},
  {rule_id: 'A10-C2', category: 'A10', requires: ['server fetches user url', 'internal network access'],
   name: 'User URL fetch reaching the internal network confirms SSRF'},
  {rule_id: 'A10-C3', category: 'A10', requires: ['ssrf', 'internal network access'],
   name: 'SSRF with internal network access confirms SSRF impact'}
] AS def
MATCH (c:OWASPCategory {id: def.category})
OPTIONAL MATCH (i:Indicator) WHERE i.text IN def.requires
WITH def, c, collect(DISTINCT i) AS found
WHERE size(found) = size(def.requires)
MERGE (r:Rule {rule_id: def.rule_id})
SET r.name = def.name,
    r.rule_type = 'DETECTION',
    r.match_mode = 'ALL',
    r.salience = 200,
    r.source = 'OWASP Top 10 2021'
MERGE (r)-[:CONCLUDES]->(c)
WITH r, found
UNWIND found AS i
MERGE (r)-[:REQUIRES]->(i)
WITH r
RETURN r.rule_id AS created, count(*) AS conditions
ORDER BY created;


// -------------------------------------------------------------
// Block 2: Validation. Must return NO rows.
// -------------------------------------------------------------
MATCH (r:Rule)
WHERE NOT (r)-[:REQUIRES]->() OR NOT (r)-[:CONCLUDES]->()
RETURN r.rule_id AS incomplete_rule;


// -------------------------------------------------------------
// Block 3: Summary per category
// Expected: 46 single rules and 20 combined rules (66 total)
// -------------------------------------------------------------
MATCH (r:Rule)-[:CONCLUDES]->(c:OWASPCategory)
RETURN c.id AS category,
       sum(CASE WHEN r.rule_id CONTAINS '-R' THEN 1 ELSE 0 END) AS single_rules,
       sum(CASE WHEN r.rule_id CONTAINS '-C' THEN 1 ELSE 0 END) AS combined_rules
ORDER BY category;
