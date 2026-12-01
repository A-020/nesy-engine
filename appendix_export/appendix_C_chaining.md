# Appendix C: chaining rules

Source: run manifest data/eval/2026-11-08_main/manifest.json; KB fingerprint 14d02d6863e40a65cc0ce8b82a98f21da5f6938087d4fd89630fa0578b01d686; checker check-1.6, parser prompts 1.3, schema 1.1.

Source: `engine/forward_engine.py` (the rules are fixed in code; the 66 detection rules are in `appendix_C_detection.csv`). Level names are the engine's own (`engine/explanation.py`).

| Rule | Level | Logic | KB relationship |
| --- | --- | --- | --- |
| CHAIN-TECH | 2 (Technique chaining) | For every detected OWASP category, assert each MITRE technique that exploits it. | `(:Technique)-[:EXPLOITS]->(:OWASPCategory)` |
| CHAIN-TACTIC | 3 (Tactic chaining) | For every asserted technique, assert each ATT&CK tactic it belongs to, in kill chain order. | `(:Technique)-[:PART_OF_TACTIC]->(:Tactic)` |
| MIT-OWASP | 4 (Mitigation and severity) | For every detected OWASP category, retrieve the OWASP mitigations recorded for it. | `(:OWASPCategory)-[:MITIGATED_BY]->(:Mitigation)` |
| MIT-MITRE | 4 (Mitigation and severity) | For every asserted technique, retrieve the MITRE mitigations (M1xxx) that mitigate it. | `(:MitreMitigation)-[:MITIGATES]->(:Technique)` |
| SEV-AGG | 4 (Mitigation and severity) | After all other rules, score each detected category as the midpoint of its CVSS range, take the highest score as the composite score and label it on the CVSS v3.1 scale (confidence is reported separately: HIGH if a combined rule fired, otherwise MEDIUM). | `OWASPCategory.cvss_range property (no relationship)` |

Firing order: detection rules (level 1, unique salience each) fire first; then CHAIN-TECH, CHAIN-TACTIC, MIT-OWASP and MIT-MITRE by salience; SEV-AGG fires last. Activations of one rule fire in alphabetical order of their matched facts (LexicalStrategy, see appendix F).
