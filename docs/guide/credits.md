# Credits

[Back to the README](../../README.md) · [Guide index](README.md)

Lacuna builds on established testing research. It invents none of the ideas below; it combines them.

## R-QPS: the four dimensions

There is no STRIDE-style framework for testing gaps, so Lacuna tags every finding with a composite of four well-known models:

| Dimension | Source | What Lacuna takes from it |
|-----------|--------|---------------------------|
| **R**isk | Risk-based testing, as taught in the ISTQB syllabus | Test effort in proportion to quality risk, not line count |
| **Q**uadrant | The Agile Testing Quadrants, introduced by Brian Marick and popularised by Lisa Crispin and Janet Gregory | Breadth of test types, from unit tests (Q1) to performance and security (Q4) |
| **P**yramid | The test pyramid, popularised by Mike Cohn | A balanced portfolio: many unit tests, fewer integration tests, few end-to-end tests |
| **S**ize | Google's small / medium / large test sizes | Isolation scope: no I/O for small, localhost for medium, external services for large |

## The phased audit

The guided audit follows the pattern of threat-modeling MCP servers that walk an agent through the STRIDE phases one step at a time. Lacuna applies the same idea to test quality: the server steers the agent through fixed phases with tool boundaries and output schemas, and every finding must cite evidence.

## Further reading

- [docs/architecture/master-spec.md](../architecture/master-spec.md): the full design, including each R-QPS scale.
- [docs/architecture/architecture.md](../architecture/architecture.md): system overview and data flow.
