# About this build

This documentation was built on **2026-12-28 06:18 UTC** from commit 472d99a on branch main, for **accompy 0.3.43** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 472d99ad347be2bb3a9a098229f38c5d7ce32901 |
| Branch              | main                                     |
| Tags at this commit | 0.3.43                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/accompy    |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/accompy                                                            |
| Run          | 52238025630                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | f4c8ec85a646027fcb0efa04ff56568b735a7187 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.36  |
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

Latest release: 0.3.43, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/thorwhalen/accompy && cd accompy
git checkout 472d99ad347be2bb3a9a098229f38c5d7ce32901
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
