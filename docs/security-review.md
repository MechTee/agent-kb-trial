# Security review of third-party tools

Checked on 24 December 2026, before the first use, by reading the code of the pinned versions and by looking up the GitHub and OSV
advisory databases. The review was done by a language model; no human has repeated it.

| Tool | Used for | Pinned to | License | Finding |
| --- | --- | --- | --- | --- |
| Open Knowledge Format skills | arm O1 | commit `dfef2d1572aba0f9a1b7d305f6cf02836b62cce1` | Apache-2.0 | Two Python scripts that read Markdown inside the bundle. No network, no subprocess, no writes. Links that leave the bundle are rejected |
| ICM scripts | arm I1 | commit `8bc2f5610d3843b3ffa31a142effe6b6337fef3c` | MIT | Two of the scripts are used (`links.py`, `index.py`). No network, no subprocess, writes only index files inside the workspace |
| obsidian-wiki | arm W1 | 2026.12.5, SHA-256 `36b19b1d…e9f435` checked on every install | MIT | Safe with the measures below. Without them it asks PyPI for updates once a day, can call a paid API for decisions, can sync with a git remote and can install session hooks |
| qmd | evaluated, not used | 2.9.0, installed without scripts | MIT | Two open advisories of high severity in the transitive package `tar` 7.5.24 (GHSA-3wwj-8j6r-q339, GHSA-343g-5v7x-x325). The search command does not load that package |

## Measures

- **Two sandboxes.** Every agent runs in a bubblewrap sandbox that shows its store, a read-only `/usr` and an empty home. An arm's own
  command-line tool runs in a second sandbox inside the first: no network, no credentials, an empty environment.
- **No hooks, no updates.** obsidian-wiki is set up with `--no-hooks`, `OBSIDIAN_WIKI_NO_UPDATE_CHECK=1` and `OBSIDIAN_AUTO_SYNC=0`.
- **Keys.** API keys live outside the repository and reach only the agent's process, through its environment. An agent could print its
  own key into its trace; traces stay in `runs/`, which git ignores.
- **Network.** Agents need the network to reach their model. Web tools are switched off, but the shell of an agent is not cut off from
  the internet. The corpus is synthetic, so nothing confidential can leak, and the golds are not in the sandbox.

- **Logins.** Two parts of the main runs used subscriptions instead of keys. A session then got only a short-lived access token, never the
  token that renews it, so an agent could not have kept the access or logged the owner out.

## Python packages

The benchmark uses only the standard library. The analysis needs `numpy` 2.3.5 and `scipy` 1.16.3 from PyPI, run by `uv` in an
environment of its own. The test suite also ran on CPython 3.9.25, which `uv` fetched from the python-build-standalone releases and
checked against the hash that it ships with.

## Paper and site

- **Typst** 0.15.1 builds the PDF. The binary is the official release from GitHub, its SHA-256 compared with the digest that GitHub lists
  (`a6d077d0…d33118c`); the project publishes no signed attestation. It only reads local files, and the paper uses no packages.
- **npm packages** of the site were already locked in the repository. They were installed with `npm ci --ignore-scripts`. `npm audit` reports five
  known vulnerabilities (two high, three moderate), all in packages that run at build time on our own files. They were there before this
  change and are not touched by it.
