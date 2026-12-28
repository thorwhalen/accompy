# About this build

This documentation was built on **2026-12-28 07:02 UTC** from commit 790c2c6 on branch main, for **accompy 0.3.47** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 790c2c6e7f626fa47acf1901e3ef8d22c851e9f5 |
| Branch              | main                                     |
| Tags at this commit | 0.3.47                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/accompy    |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/accompy                                                            |
| Run          | 52244110043                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 1d0839e8352915b072dd6dd191aaf5c0d6357a80 (in the history of the built commit) |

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

Latest release: 0.3.47, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/thorwhalen/accompy && cd accompy
git checkout 790c2c6e7f626fa47acf1901e3ef8d22c851e9f5
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
