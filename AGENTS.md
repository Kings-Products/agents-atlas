# Agents Atlas

Python CLI (`agents-atlas`) that reads a Claude Code plugin repository (a marketplace, or a single
plugin, plus the folders of skills, agents and slash commands its config names; with no plugin, those
folders or the usual ones are enough) and generates a static reference site. Package `agents_atlas` under `src/`; `build` writes
the site and `inspect` prints the JSON model. It never calls a model nor the network: everything
comes from the files and from git.

## Layout

| Module | Role |
|---|---|
| `__init__.py` | The public API (`__all__`): `read_repository`, the model types and enums, `ConfigError`, `RepositoryError` |
| `cli.py` | Argument parsing, the `build` and `inspect` commands and their output |
| `reader.py` | `read_repository`: runs the steps below and returns a `Model` |
| `model.py` | Dataclasses and `StrEnum`s behind the JSON |
| `_discovery.py` | Finds the marketplace, the plugin folders (local copies of external plugins included), where their manifest and entry put the items, and the groups of folders outside plugins |
| `_plugin.py` | Reads the slash commands, skills, agents and evals of one plugin, and the owner of each eval; or the items of a group of folders |
| `_hooks.py` | Reads the hooks of a plugin (`hooks/hooks.json`, manifest, marketplace entry) and of the front matter of skills and commands |
| `_automations.py` | Reads the automation files of `automations.path`, with their limits and warnings |
| `_address.py` | Takes user, password and query out of addresses |
| `_relations.py` | Mentions and calls between slash commands, skills and agents; the rules are its docstring |
| `_markdown.py` | Code blocks, headings, numbered steps, sections, quoted phrases and the summary sentence |
| `_tools.py` | Splits the tools a command allows, and groups the tools of an agent by service |
| `_commands.py` | Finds the commands named by the config rules |
| `_config.py` | The `agents-atlas.yml` config |
| `_files.py` | The only reader of repository files: no links, no paths outside, size and encoding checks |
| `_yaml.py` | YAML 1.2 loading, front matter and its tolerant fallback |
| `_unicode.py` | Replaces the lone surrogates that must not reach the model |
| `_gitinfo.py` | Repository name, commit and dates of last change; the one hardened git call |
| `render/` | Turns a `Model` into the site; its public API is `build_site` and `SiteOptions` |

Inside `render/`:

| Module | Role |
|---|---|
| `_site.py` | `build_site`: renders into a temporary folder, then publishes it |
| `_context.py` | Indexes of the model shared by every page: items, callers, services, code span lookup |
| `_links.py` | Page paths (collision free), relative links and GitHub addresses |
| `_home.py`, `_plugin_page.py`, `_item.py`, `_guides.py`, `_legend.py`, `_shell.py` | Data of Home, plugin pages, command, skill and agent pages, guides, Icons, and what surrounds every page |
| `_automations.py` | The index and pages of Automations, their block of Home and the guide links; the graph of cards of each page is drawn by the library `yaml2flow`, as every drawing of the site is |
| `_wiki.py` | Reads the guides folder and its `_Sidebar.md` |
| `_images.py` | The images of the guides, copied into the site |
| `_icon.py` | Reads the icon of the config and turns it into a `data:` URI |
| `_flow.py` | The drawings of who calls whom: the Flow page, the Map of a plugin, the Flow of a command or skill |
| `_hooks.py` | Hooks in words and rows, for the sections, the search and the drawing |
| `_hook_flow.py` | The drawing of the hooks of a plugin, on the Flow page |
| `_drawing.py` | A drawing of boxes and lines through `yaml2flow`, with the icons of the site and without the list and legend of the library |
| `_views.py`, `_format.py` | Typed values handed to the templates and the short texts they show |
| `_markdown.py`, `_text.py` | Safe Markdown, and the links of a repository's text |
| `_host.py`, `_menu.py`, `_scope.py` | A site inside a page of an existing one (`--host-page`): the host page as template, the groups that go into its menu, and CSS rewritten to apply only inside the container |
| `_evals.py`, `_sources.py` | The rules of the evals table, and the raw sections of a body |
| `_llms.py`, `_rewrite.py` | The Markdown copy of each page, `llms.txt` and `llms-full.txt`; Markdown of a repository parsed and written again |
| `_search.py`, `_assets.py`, `_output.py`, `_options.py`, `_environment.py` | Search index, static files, output folder safety, options, Jinja |
| `templates/`, `static/`, `licenses/` | Pages, `site.css` (tokens first: what `--style` overrides), `maps.css` (the theme of the drawings), `site.js`, `flow.js` (drawings only), fonts, licence texts |

A page is a list of `Section`s, each drawn by `templates/sections/<id>.html`: a new section is one
entry of that list and one template. The sidebar shows the site's name (the marketplace's or plugin's) beside the
product icon, in `templates/partials/brand.html`; the icon there and `static/favicon.svg` are one
drawing, made for 16 and 20 px. The `icon` of the config takes the place of both as a `data:` URI;
in the sidebar it follows the theme picked on the site through the `color-scheme` of `site.css`,
while the tab follows the browser.

A leading underscore marks a module that is not public API. Tests mirror `src/`: `tests/test_<module>.py`
(without the underscore) covers `src/agents_atlas/[_]<module>.py` (`tests/render/` covers
`render/`; its browser tests need an installed Chrome, or `CHROME`, and are skipped without one), and `tests/helpers.py` builds small
repositories in temporary folders. No content of a real repository is committed.

Repository-specific knowledge never goes in the package: it belongs in the repo's `agents-atlas.yml`.

## Config

`agents-atlas.yml`, optional, at the root of the repository that is read; `--config` picks another
file. An unknown key or a wrong type is a `ConfigError`.

```yaml
commands:                          # link commands in code, such as `tool disk`, to their repository
  - prefix: tool
    repository: owner/tools
    folders:                       # optional: command name to folder of that repository
      disk: Scripts/Disk
    ignore: [help]                 # optional: command names that are not listed
exclude:                           # paths from the root; `*` also matches `/`
  - "plugins/*/evals"
guides:
  path: wiki                       # folder of Markdown, relative to the config file
  home: 4                          # guides on Home: true (all), false (none) or the first N
  attach:                          # pages shown on the page of an item instead of in Guides
    brew: Brewing                  # name, plugin/name or plugin/skills|agents|commands/name
                                   # to a page or a list of pages
automations:
  path: docs/automations           # one .yml per automation, ordered by file name
icon: docs/icon.svg                # SVG or PNG up to 50 KB instead of the product icon; same path rules
skills:                            # folders of skills outside plugins
  - path: design-templates         # relative to the repository root, also with --config
    name: Design templates         # optional: default is the folder's name
    description: ...               # optional
agents:                            # the same entries, for folders of agents
slash_commands:                    # and of slash commands (`commands` is taken by the scripts)
```

## Folders outside plugins

The entries of `skills`, `agents` and `slash_commands` that have one name make a group, a `Plugin`
of the model with `kind: folder` (left out of the JSON of a plugin): no namespace, version, install
command nor manifest. Its `folder` is the one above its folders. The keys are named as the lists of
the model they fill.

- Skills are the direct subfolders with a `SKILL.md`; agents are the other `.md` files at any depth,
  `README.md` aside, named by their front matter alone, and one Claude Code would skip is not listed
  (`_skip_reason`); commands are read as those of a plugin. What a plugin or an earlier group has is
  not repeated. A skill wins over a command of its name, which is not listed. A group has at most one
  folder of each kind.
- With no marketplace, no `plugin.json` and none of the three keys, `.claude/{skills,agents,commands}`
  make the group `.claude` and the same folders at the root a group named after the repository. A
  repository with either file never looks for them. A file of that root `commands/` needs front
  matter. In a repository folder called `.claude`, the nested group is `.claude/.claude`.
- A group has no namespace: what is typed for one of its commands comes from `typed_name`.
- A path that is not a real folder of the repository, a path listed twice in a key, a name already
  used by a plugin or twice in a key, and two descriptions for one group are a `ConfigError`. A group
  with nothing to list is a problem and is not shown; with no plugin and no group left, or nothing
  found, the run ends with a `RepositoryError` (exit 2).

## Slash commands

Two things are called commands. A **slash command** is an item of a plugin (`commands/*.md`, or
the `commands` key of the manifest or entry): `ItemKind.COMMAND`, `SlashCommand`,
`Plugin.slash_commands`, "command" on the site. The **commands of the config** (`commands:`,
`CommandRule`, `find_commands`, `_commands.py`) link scripts of other repositories and are
"scripts" on the site. Names, texts and docs must not mix them; the public config key stays.

- Claude Code treats a command file as an older form of a skill, so `SlashCommand` is a `Skill`
  and goes through the same readers, pages and rules. What differs: the name comes from the file
  (subfolders add `:` segments; the front matter `name` is only an alias), the path is a file, so
  no sibling is one of its files, and it has an argument hint, allowed tools and a model.
- Listed `commands` replace the default folder. An inline `content` of the object form has no file:
  its lines all point at its entry in the manifest.
- A group of folders has commands like a plugin, with no qualified name: `/name` only.
- A command is the target of a call only when a description declares it, as a skill is: in the
  text, "run `/x`" is mostly advice to the reader. Where a command shares its name with a skill or
  an agent, only the slash form (or "`x` command") is the command.

## Site rules

- Text of a repository is untrusted: templates autoescape, Markdown goes only through
  `render/_markdown.py` (no raw HTML, web and mail links only; the only images are raster files of
  the guides folder, copied into the site). A `guides.path` or `icon` of the repository's own config
  stays inside the repository. The icon is embedded, never a file of the site, because it may be SVG.
- A site without groups of folders is byte for byte what it was without the feature: their words and
  icon only show when the model holds one. A group is a "skill folder" while every group of the site
  holds only skills, and a "folder" otherwise (`folder_noun`).
- With slash commands, or on a site of folders alone, a sentence names only the kinds the site has
  (`SiteContext.named`).
- A site without slash commands shows nothing of them: their words and icon only show when the
  model holds one, and the JSON leaves `slash_commands` out when empty. `site.css` and `site.js`
  carry the support for every site.
- Unless `llms` is false, every page but Icons is also written as Markdown, from the data its template
  draws, built a second time with `PageLinks.markdown`: `texts_for` then gives Markdown where a
  template gets `Markup`, and any other text of that data is plain and `_llms.py` escapes it. A new
  section needs its template and its case in `_llms.py`; a section without one fails the build. Turned
  off, the site has no text file, line, head link nor `llms.css`.
- A site without guides is byte for byte what it was without the feature: what only guides need,
  `static/guides.css` included, is written only when there are guides. The one exception is that
  sheet on a site with automations, whose index is drawn with its cards.
- The site works from `file://` and from any sub-path, and loads nothing from the network.
- A list of a plugin page or of the sidebar with many rows starts short, with a button for the rest;
  the tables also get a filter that looks at every row. `site.js` builds all of it, with `MANY` and
  `FIRST`, so the HTML holds every row and no control.
- A count of zero is never shown, and a kind the site does not have gets no legend, filter or Icons
  entry.
- The only inline script is the theme init of `base.html`.
- With `--host-page` every page is the host page with `templates/fragment.html` in it. Nothing else
  changes without it: the shared sheets and scripts are transformed at build time, in
  `_assets.py`, and `static/host*.{css,js}` are added to them.
  - Sheets are scoped to `.agents-atlas`, and the queries on the width of the window become
    queries on the content column; a new width needs its entry in `_HOSTED_WIDTHS`.
  - Scripts run wrapped, with a `document` that holds only the container: what a script asks of
    the frame of the site is listed in `FRAME` of `host.js`.
  - The menu lists the items of the current plugin only; `menu.json` holds all of them.
  - `host.group` and `host.item` of the config are markup, written into every page as they are:
    they are trusted as a `--style` file is. Only the values that fill their placeholders are
    escaped.
  - Without guides, `optional.guide` may be an `http(s)` address or a relative path, a link to a
    page of the host site.
- A `mermaid` block of a guide or attached page is drawn by `static/diagrams.js`; the raw bodies of
  skills, agents and commands stay as code, and a site without such a block ships no Mermaid.
  `static/vendor/mermaid.min.js` is never edited (see CONTRIBUTING.md). The source of a diagram is
  untrusted: every setting is in Mermaid's `secure` list, the drawing is cleaned before it is
  shown, and the page gets a policy that loads nothing from outside the site.
- Anything a theme may change is a token of the first section of `static/site.css`; contrast of the
  tokens is tested in both themes.
- Third-party files shipped in the package keep their licence text in `render/licenses/` and are
  cited in `NOTICE`.

## Hooks

- Every handler type is kept, and an unknown event or type is shown with its raw name. A JSON file
  of another shape has no hooks; a bad part is a problem and the rest is read. Agent front matter
  hooks are ignored.
- The manifest adds to `hooks/hooks.json`; for an event the marketplace entry declares, its entries
  replace the manifest's.
- The values of HTTP headers and environment variables, and the user, password and query of an
  address, never reach the model: only names are kept. An address that does not read as a scheme
  and a host is left out whole. The command and the prompt are shown as written.
- Pages say only what the file says: no default and no invented description. A matcher that is a
  pattern is shown as written. Nothing calls a hook, so it has its own drawing and no calls.
- A site without hooks shows nothing of them and the JSON leaves `hooks` out when empty. Only
  `site.css`, `site.js` and `flow.js` carry the support for every site, and `maps.css` for every
  site with a drawing.
- What runs is told by the command only when it is sure: else the command is shown. A file is linked
  only when it is written below the plugin's root, since a hook runs in the user's folder.
- One file is read up to `_MAX_HOOKS` hooks and `_MAX_FILE_CHARS` characters; what is cut or left
  out is a problem, never silent.

## Automations

- A file is `name`, `description`, `group`, `trigger` and `cards`; a card has `name`,
  `description`, `note`, `needs`, `passes`, `optional` (text, or `reason`, `setting`, `default`,
  `guide`), `when`, `automation`, `waits` and `steps` (a text, or `name`, `uses`, `note`, `waits`,
  `automation`). The file name is the id.
- Scalars are read as written. `true` alone marks `optional` or `waits`; `null`, `~` and nothing
  are absent, except as `optional.default`.
- `automations.groups` of the config orders the groups; the others follow as the files name them.
- `uses` names a skill, agent or command, a command of the config, or a script file of a plugin by
  its name or the end of its path.
- "Used by" on an automation and "Used in automations" on an item are computed, never written.
- Only those keys are followed, and names, lists, the text kept of one file and its problems have
  the limits of `_automations.py`; what is cut, unknown or does not resolve is a problem, and a
  `needs` that closes a cycle is cut.
- A site without automations has nothing of them: `automations.css` is written only with them,
  `cardgraph.*` only with them or with a drawing, and the JSON leaves the key out.
- The graph of cards is `yaml2flow`: `cardgraph.css` and `cardgraph.js` are its sheet and script, and
  `static/automations.css` is its theme. Its ids take the prefix `cg`, which the anchors of the cards
  depend on. A change to the drawing itself belongs in the library. A site with a drawing of boxes
  and lines has those two files too.

## Drawings

- `yaml2flow` places and draws the boxes and lines, in Python, so the same model gives the same
  drawing and it can be read without JavaScript. `_flow.py` and `_hook_flow.py` say which columns,
  boxes and lines there are and in what order; `_drawing.py` hands them over. A change to the places,
  the lines, the highlight or the card of a line belongs in the library.
- Ids of a drawing start with `draw-`, and the ident of a line (its row in the list) must not.
- `static/maps.css` is the theme of the drawings, written only with one. `static/flow.js` holds the
  tools around them (mentions, search, filter, view, files, address) and tells a drawing with
  `yf:layout` or `yf:close` when it changed what the drawing shows.
- A plugin with a column longer than `MAX_COLUMN` or more lines than `MAX_LINES` is only listed, and
  the page says so. Above `MAX_PLUGIN_CHIPS` plugins the filter is a `<select>`.
- Where calls are few (`FEW_CALLS`) the Flow page, or the Map of a plugin, starts with its mentions
  shown; the server renders that state and `flow.js` reads it from the button.
- An item with no call, mention or script, from it or to it, is named in a fold of its plugin instead
  of having a row; the fold starts open up to `MAX_OPEN_UNLINKED` names. The toggle of the mentions
  never moves an item in or out of it, nor opens it: only a new filter does, and the person.
- Commands share the column of the skills, before them, since both start the work: the geometry
  has no case of its own for them. The column title says what it holds.
- A drawing of agents only puts its column at the left and lets the lines between them reach across
  the free width: at the place of the agents they would pile up at one edge.
- A row never states that an item calls nothing while something else in it says more: who reaches
  the item, or the mentions it lists. A plugin with no line at all has no drawing, only its list.
- Every line of a drawing has an entry in the list with the same information, and can be reached by
  pointer and by keyboard. A click shows all the lines under the pointer, so crossing lines do not
  hide each other. Narrow windows show the list only.

## Code standards

- Docstrings: Google style, English, on every public module, class, function and method (one-line
  summary; a discussion only when it adds a why; `Args:`/`Returns:`/`Raises:` when the signature does
  not say it). `ruff` rule group `D` enforces it outside `tests/`.
- A docstring or comment must make sense to someone who opens only that file. Comments only for a
  non-obvious why.
- Closed sets are `enum.StrEnum`s, never string literals.
- Shapes we own are `@dataclass`es (frozen/slots where it fits); raw YAML passed through untouched
  stays in plain mappings typed `YamlMapping`.
- YAML is read with YAML 1.2 core rules; use `_yaml.load_yaml`, never `yaml.safe_load`.
- Repository files are read through `_files.Tree`, never with `pathlib` reads: the repository may
  come from someone else.
- A bad file is reported in `problems` and never stops the run.
- Output is deterministic: sorted iteration, no timestamps of the run.
- Imports are relative inside the package. Modules that are not public API start with `_`; the public
  API is exported in `__init__.py` with `__all__`.
- One job per function, named by purpose, with type hints everywhere, `pathlib` for paths and explicit
  named parameters (no `**kwargs` bags). Split a function that mixes parsing, decision and assembly.
- Tests mirror `src/` (one module per source module), names state the behaviour, bodies run Given /
  When / Then separated by blank lines, one behaviour per test.

## Documentation

The pages of the site are in the repository's wiki, not here; `_Sidebar.md` of the wiki says which
pages go to the site, their order and names. `docs/` holds the theme and `python -m docs`, which
builds the site from the wiki with Zensical into `build/docs-site` and checks it.

| Module | Role |
|---|---|
| `docs/__main__.py` | Gets the wiki (`DOCS_WIKI`, or a clone of the published one), builds and checks |
| `docs/wiki.py` | The sidebar, the conversion of wiki links and the description of each page |
| `docs/checks.py` | Empty pages, anchors, README links, the pages of the text files, the pointers to them, the CLI option tables of `CLI.md` and the key tables of `Configuration.md` |
| `docs/theme/main.html` | The line under each title that points an AI to the text of the page |
| `docs/assets/`, `docs/config.yml`, `docs/logo.svg` | Theme; `icon.svg` is the product icon at 24 px and up, `favicon.svg` the 16 px one |

The site is also published as text ([llms.txt](https://llmstxt.org)) by the `llmstxt` plugin of
Zensical, which `python -m docs` configures from the sidebar: a Markdown copy of each page as
`index.md` beside its HTML, `llms.txt`, `llms-full.txt` and the `describedby` and `alternate` links
of each head.

A new command, option or config key fails the build until its wiki page lists it. So does a page with
no paragraph under its title: its first sentence describes the page in `llms.txt`. A text change goes
in the wiki branch `pr-<number>` of its pull request.

## Releases

| Workflow | Does |
|---|---|
| `main.yml` | On a push to `main`: tag and GitHub Release (from the PR title), `deploy / pypi`, then the site |
| `site-publish.yml` | Publishes the documentation on GitHub Pages; called by the release, or run by hand from `main` |
| `wiki-sync.yml` | Publishes the wiki branch of a merged PR |

PyPI trusts `main.yml` and the `pypi` environment (trusted publishing, project `agents-atlas`): renaming
either one breaks publishing. `README.md` is also the PyPI page, so its links are absolute.

## Commands

- Install: `pip install -e . ruff`; for the documentation, `pip install -e '.[docs]'`
- Tests (same as CI): `python -m unittest discover -s tests`
- Lint: `ruff check . && ruff format --check .` (the CI pins the ruff version)
- Documentation site: `DOCS_WIKI=<folder of the wiki> python -m docs`

## Rules

- Everything committed is in English.
- Workflow YAML never holds inline script logic: it only calls reusable workflows and actions. A step
  that needs multi-line shell is a stop-and-ask, not a `run:` block.
- One workflow per PR (`pr.yml`: Verify, Tests and Docs, Result, Self-update). Automatic runs only on ready (non-draft) PRs.
  `title-recheck.yml` depends on the job name `Verify` and the step name `PR title`.
- Self-update merges by itself, once green, only the Kings Agent's `[NONE]` PRs that change nothing outside `.github/`.
- CI runs on PRs to `main` and `epic/**`: work that takes several PRs goes through an epic branch.
- The version comes from git tags (hatch-vcs); never write it in a file.
- The release type is the PR title prefix: `[MAJOR]`, `[MINOR]`, `[PATCH]` or `[NONE]`, demanded only on
  PRs into `main`: a PR into an epic releases nothing. The project stays
  on 0.x until the owner decides on 1.0.0: never open a `[MAJOR]` PR without being asked.
- Third-party actions, if ever needed, are pinned by commit SHA with the version in a comment;
  `actions/*` and `Kings-Platform/*` use the tag.
- Comments explain only a non-obvious technical why.
