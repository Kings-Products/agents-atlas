# Agents Atlas

<p align="center"><img width="380" src="https://raw.githubusercontent.com/Kings-Products/agents-atlas/main/docs/logo.svg" alt="Agents Atlas"/></p>

[![Version](https://img.shields.io/pypi/v/agents-atlas?label=version&color=orange)](https://pypi.org/project/agents-atlas/)
![Python](https://img.shields.io/badge/python-3.11+-blue?logo=python)
[![Documentation](https://img.shields.io/badge/GitHub_Pages-documentation-8250df?logo=githubpages&logoColor=white)](https://kings-products.github.io/agents-atlas/)
[![License](https://img.shields.io/badge/license-Apache--2.0-brightgreen)](https://github.com/Kings-Products/agents-atlas/blob/main/LICENSE)

Documentation for your agent extensions: plugins, skills, agents and hooks.

A Python command line tool that reads a plugin marketplace, a plugin or folders of skills, agents and commands,
and generates a static reference site. It also draws who calls whom. For now, it reads only Claude Code extensions.

<p align="center"><img width="97%" src="https://raw.githubusercontent.com/Kings-Products/agents-atlas/main/docs/assets/demo.png" alt="Flow page of a generated site, showing which skills call which agents and scripts"/></p>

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

# The same repository as a JSON model
agents-atlas inspect path/to/repo -o model.json
```

## Documentation

> [!IMPORTANT]
> The [site](https://kings-products.github.io/agents-atlas/) has the complete documentation: getting started,
> features, commands and configuration.

To have an AI set the tool up, give it
[the documentation in one file](https://kings-products.github.io/agents-atlas/llms-full.txt).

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
