"""Task 2.3: Fact model for the engine's working memory.

Each class is one fact type. Detection rules match Indicator facts.
Chaining rules then assert the other fact types.
"""
from experta import Fact


class Indicator(Fact):
    """An observed weakness, e.g. Indicator(text='no rate limiting')."""


class Vulnerability(Fact):
    """A confirmed OWASP category, e.g. Vulnerability(id='A07')."""


class Technique(Fact):
    """A MITRE technique linked to a vulnerability through EXPLOITS."""


class Tactic(Fact):
    """A MITRE tactic linked to a technique through PART_OF_TACTIC."""


class Mitigation(Fact):
    """An OWASP or MITRE mitigation for a confirmed finding."""


class Severity(Fact):
    """The aggregated severity of all confirmed vulnerabilities."""


class Goal(Fact):
    """Control fact. Goal(stage='severity') triggers severity aggregation last."""
