# About this build

This documentation was built on **2026-12-23 20:17 UTC** from commit 02ac4eb on branch main, for **accompy 0.3.39** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.3.39) is behind the latest release on PyPI (0.3.40): `pip install accompy` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 02ac4ebad1fc1f06245033fc10b29f11de5f9c80 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/accompy    |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/accompy                                                            |
| Run          | 51428429678                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 02ac4ebad1fc1f06245033fc10b29f11de5f9c80 (in the history of the built commit) |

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

Latest release: 0.3.40, newer than the documented version (0.3.39).

## Reproduce

```bash
git clone https://github.com/thorwhalen/accompy && cd accompy
git checkout 02ac4ebad1fc1f06245033fc10b29f11de5f9c80
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
