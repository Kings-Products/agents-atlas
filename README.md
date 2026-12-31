<h1 align="center">
    <img width="380" src="https://raw.githubusercontent.com/Kings-Products/agents-atlas/main/docs/logo.svg" alt="Agents Atlas"/>
</h1>

<div align="center">

A command line tool that builds a static reference site of your plugins, skills, agents, commands and hooks.

[Documentation](https://kings-products.github.io/agents-atlas/) · [Getting started](https://kings-products.github.io/agents-atlas/getting-started/) · [Features](https://kings-products.github.io/agents-atlas/features/) · [PyPI](https://pypi.org/project/agents-atlas/)

[![Version](https://img.shields.io/pypi/v/agents-atlas?label=version&color=orange)](https://pypi.org/project/agents-atlas/)
[![CI](https://img.shields.io/github/actions/workflow/status/Kings-Products/agents-atlas/main.yml?branch=main&event=push&label=CI)](https://github.com/Kings-Products/agents-atlas/actions/workflows/main.yml?query=branch%3Amain)
![Python](https://img.shields.io/badge/python-3.11+-blue?logo=python)
[![Documentation](https://img.shields.io/badge/GitHub_Pages-documentation-8250df?logo=githubpages&logoColor=white)](https://kings-products.github.io/agents-atlas/)
[![License](https://img.shields.io/badge/license-Apache--2.0-brightgreen)](https://github.com/Kings-Products/agents-atlas/blob/main/LICENSE)

</div>

<p align="center">
    <picture>
        <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/wiki/Kings-Products/agents-atlas/images/demo-dark.webp"/>
        <img width="97%" src="https://raw.githubusercontent.com/wiki/Kings-Products/agents-atlas/images/demo-light.webp" alt="Tour of a generated site: search, a skill page, the Flow, an automation, a guide, the pages inside another site and the text for AI"/>
    </picture>
</p>

## Highlights

For now, it reads only Claude Code extensions.

- **[What is read](https://kings-products.github.io/agents-atlas/features/):** a plugin marketplace, one plugin, or folders of skills, agents and commands
- **[Flow](https://kings-products.github.io/agents-atlas/features/pages/#flow):** a drawing of who calls whom, and where each call was written
- **[Automations](https://kings-products.github.io/agents-atlas/features/automations/):** what you describe in YAML, drawn step by step
- **[Guides](https://kings-products.github.io/agents-atlas/features/guides/):** your Markdown pages, such as a wiki, as part of the site
- **[Existing site](https://kings-products.github.io/agents-atlas/features/existing-site/):** the pages can go inside a documentation site you already have
- **[Text for AI](https://kings-products.github.io/agents-atlas/reference/output/#text-for-ai):** `llms.txt` and a Markdown copy of the pages

## Requirements

| Tool | Version |
|---|---|
| Python | 3.11 or newer |
| git | Optional: repository links and dates of last change |

## Install

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install agents-atlas
```

## Quick start

```bash
# Build the reference site of a repository, then open site/index.html
agents-atlas build path/to/repo -o site

# The same pages inside a page of your own site
agents-atlas build path/to/repo -o html/reference --host-page html/reference/index.html

# The same repository as a JSON model
agents-atlas inspect path/to/repo -o model.json
```

## Documentation

> [!IMPORTANT]
> The [site](https://kings-products.github.io/agents-atlas/) has the complete documentation: getting started,
> features, commands and configuration.

To have an AI set the tool up, give it
[the documentation in one file](https://kings-products.github.io/agents-atlas/llms-full.txt).

## Third-party software

<details>
<summary>Libraries, fonts, icons and logos it uses, with their licences</summary>

| Name | What for | Licence |
|---|---|---|
| [Mermaid](https://github.com/mermaid-js/mermaid) | Draws the `mermaid` blocks of guides; part of a site only when it has one | MIT; its file also holds libraries under MIT, ISC, BSD-3-Clause, Apache-2.0 and EPL-2.0 |
| [Lucide](https://lucide.dev) | Icons of the site | ISC; parts from Feather, MIT |
| [LobeHub Icons](https://github.com/lobehub/lobe-icons) | Logos of model makers | MIT; the logos are trademarks of their owners |
| [Public Sans](https://github.com/uswds/public-sans), [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) | Fonts of the site | SIL Open Font License 1.1 |
| [Jinja](https://github.com/pallets/jinja) | Python dependency: page templates | BSD-3-Clause |
| [markdown-it-py](https://github.com/executablebooks/markdown-it-py) | Python dependency: Markdown | MIT |
| [PyYAML](https://github.com/yaml/pyyaml) | Python dependency: YAML | MIT |
| [yaml2flow](https://github.com/Kings-Products/yaml2flow) | Python dependency: the drawings of the site and the graph of cards of automations; its sheet and script are part of a site with either | Apache-2.0 |

</details>

Versions, notices and licence texts are in
[NOTICE](https://github.com/Kings-Products/agents-atlas/blob/main/NOTICE).

## Author

<table>
    <tr>
        <td align="center">
            <a href="https://github.com/Gui25Reis">
                <img src="https://avatars1.githubusercontent.com/u/48360732" width="100px;" alt="Gui Reis's profile picture at GitHub"/><br>
                <sub>
                    <b>Gui Reis</b>
                </sub>
            </a>
        </td>
    </tr>
</table>
