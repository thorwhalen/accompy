# About this build

This documentation was built on **2026-12-23 20:14 UTC** from commit c67a944 on branch main, for **accompy 0.3.38** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.3.38) is behind the latest release on PyPI (0.3.39): `pip install accompy` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | c67a944985075f3330ce71e46887ef851aa850c4 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/accompy    |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/accompy                                                            |
| Run          | 51427792291                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | c67a944985075f3330ce71e46887ef851aa850c4 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme pydata_sphinx_theme) |
| accent        | #893466                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.3.39, newer than the documented version (0.3.38).

## Reproduce

```bash
git clone https://github.com/thorwhalen/accompy && cd accompy
git checkout c67a944985075f3330ce71e46887ef851aa850c4
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
