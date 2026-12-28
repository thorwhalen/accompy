# About this build

This documentation was built on **2026-12-28 08:59 UTC** from commit 214efa0 on branch main, for **accompy 0.3.48** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.3.48) is behind the latest release on PyPI (0.3.49): `pip install accompy` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 214efa0cfdfacd29c779df63410fbf5bc3aaa24e |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/accompy    |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/accompy                                                            |
| Run          | 52261235818                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 214efa0cfdfacd29c779df63410fbf5bc3aaa24e (in the history of the built commit) |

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

Latest release: 0.3.49, newer than the documented version (0.3.48).

## Reproduce

```bash
git clone https://github.com/thorwhalen/accompy && cd accompy
git checkout 214efa0cfdfacd29c779df63410fbf5bc3aaa24e
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
