# Contributing

Use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```sh
make setup
make check
make serve
```

`make check` runs Ruff, builds a source distribution and a wheel, installs the
wheel in an isolated environment, provisions and verifies the pinned Typst
runtime, and runs the renderer, live preview and strict documentation checks.
Use `make docs` to build the site locally in `.artifacts/docs/site/`. The
site serves as the example project; put generic Typst examples in `diagrams/`.

The [GitHub Pages site](https://garetjax.github.io/zensical-typst-diagrams/)
shows the documentation for the latest published release. Ordinary merges
and manual rehearsals build the site but never deploy it. Pages uses
**GitHub Actions** as its source, and the `github-pages` environment admits
only `main`. The deploy job checks the release tag and the public URL
before publishing the site; `zensical.toml` uses the same URL for canonical
links and the sitemap.

## Development policy

Use topic branches and Conventional Commits. Give PRs a conventional title,
such as `fix(svg): preserve text alignment`. CI checks it, and GitHub uses it
as the default merge commit subject. Keep that subject when merging. Release
PRs are titled `chore(release): vX.Y.Z`.

Follow the root [`.development.yaml`](.development.yaml) and the
[Development skill](https://github.com/GaretJax/agent-skills/tree/881e1e258a6ca0f5e7ceaef1314a5f8915b37cf6/skills/development).
Point your agent at the skill's `SKILL.md` or install the whole skill directory
in your agent's skill search path. You can inspect the project policy without
installing the resolver as a project dependency:

```sh
git clone https://github.com/GaretJax/agent-skills /path/to/agent-skills
git -C /path/to/agent-skills checkout 881e1e258a6ca0f5e7ceaef1314a5f8915b37cf6
uv run --no-project --with 'PyYAML>=6,<7' python \
  /path/to/agent-skills/skills/development/scripts/resolve.py .development.yaml \
  --change feature
```

Use the relevant change kinds and follow any additional review or testing
requirements that the resolver reports.

## Changelog and releases

The first release starts at `0.1.0`; a pre-1.0 breaking change bumps the minor
version and includes migration instructions. Use Conventional Commits to
distinguish features, fixes and internal work. [CHANGELOG.md](CHANGELOG.md) is
the source of the reviewed release notes. The first entry is written by hand.

Hatch VCS derives the Python version from Git. A clean checkout of `vX.Y.Z`
builds version `X.Y.Z`; other commits build development versions. Fetch tags
and history when building from a Git checkout (`git fetch --unshallow --tags`
if it is shallow). Building an unpacked source distribution does not need Git.

### One-time repository setup

1. [Register a private GitHub App](https://github.com/settings/apps/new) under
   `GaretJax`. Choose **Only on this account**, disable webhooks, and leave
   user authorization and callback URLs unset. Grant **Contents: read/write**
   and **Pull requests: read/write**, plus GitHub's required read-only
   metadata permission. Do not grant Workflows, Actions secrets, or
   Administration access. Install it on **only** this repository.
   Generate a private key in the app settings. Store it as the Actions
   environment secret `RELEASE_APP_PRIVATE_KEY` in **`release-pr`**, not as a
   repository-wide secret. Store the non-secret Client ID as the repository
   variable `RELEASE_APP_CLIENT_ID`. For example, using the downloaded PEM:

   ```sh
   gh secret set RELEASE_APP_PRIVATE_KEY --repo GaretJax/zensical-typst-diagrams \
     --env release-pr < /path/to/app.private-key.pem
   gh variable set RELEASE_APP_CLIENT_ID --repo GaretJax/zensical-typst-diagrams \
     --body 'YOUR_CLIENT_ID'
   ```

   Keep the PEM out of Git, chat and workflow logs. Revoke an old key in the
   app settings after a successful rotation. Without the app, a maintainer
   can use the local prepare command below and open `release/next` with the
   two generated files.
2. Create a GitHub Actions environment named `pypi`, restricted to `main`.
   Add a [pending PyPI Trusted Publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/):
   project `zensical-typst-diagrams`, owner `GaretJax`, repository
   `zensical-typst-diagrams`, workflow `release.yml`, environment `pypi`.
   A pending publisher doesn't reserve the PyPI name. No API token is needed.
3. Rehearse from `main` before enabling publishing. Dispatching the workflow
   only builds and verifies artifacts; its tag is local to the runner.

   ```sh
   gh workflow run release.yml --ref main -f version=0.1.0
   ```

4. After the rehearsal and publisher setup, set repository variable
   `PYPI_PUBLISH_ENABLED` to `true`. Leave it unset to keep publishing disabled.
   The required CI check should block release PR merges while it is disabled.

### Credentials and permissions

| Step | Credential and scope |
| --- | --- |
| CI, rehearsal, and proposal generation | The repository's temporary `GITHUB_TOKEN` with `contents: read`. Python Semantic Release writes a proposal artifact containing only the changelog and release metadata; it gets no app key or PyPI credential. |
| Open or update the release PR | The `main`-only `release-pr` environment makes the app key available to the token action in this job. GitHub exchanges an app-signed JWT for a short-lived installation token scoped to this repository. The PR action uses that token for `release/next` and its PR, so normal PR checks run. |
| Merge | The workflow does not auto-merge. The app's Contents permission is repository-scoped and allows merging PRs that satisfy branch protection. A tag push alone never starts a release. |
| Tag and hosted notes | Separate release jobs get `GITHUB_TOKEN` with `contents: write` to create the tested tag and the GitHub Release. They do not use the app key. |
| Publish to PyPI | The PyPI job has `id-token: write` and uses the `main`-only `pypi` environment. PyPI checks GitHub's OIDC identity and exchanges it for a short-lived upload token. There is no stored PyPI API token. |
| Deploy to GitHub Pages | A separate job gets `pages: write` and `id-token: write` in the `main`-only `github-pages` environment. It does not use the app key or the PyPI environment. |

Repository or environment administrators can replace secrets and change
workflow policy, but GitHub does not display stored secret values. Normal
PR checks do not use any of these protected environments.

### Prepare and merge a release PR

The [Prepare release PR workflow](.github/workflows/prepare-release.yml) runs
Python Semantic Release on pushes to `main` or on manual dispatch. A manual
run defaults to generating the proposal only. After the app is installed,
use `gh workflow run prepare-release.yml --ref main -f draft_only=false` to
open or update the PR. For local preparation, run
`uv run --locked --only-group release python ci/release.py prepare`.

The release branch is `release/next`; its PR changes only `CHANGELOG.md` and
`.release.json`. Review the version and edit the notes as needed. The bot
stops rather than replacing edits to the changelog. If `main` advances, save
those edits and refresh the proposal from the new base before reapplying
them. Don't manually edit `.release.json`.

Merging the release PR is the publishing action. The release workflow starts
on the resulting push to `main` that changes `.release.json`. It checks
GitHub for a same-repository `release/next` PR merged at that exact commit
and verifies the reviewed plan against it. Running on `main` rather than
the PR ref keeps the PyPI and Pages environments restricted to `main`.

The workflow builds and tests the tagged version, records that tag, publishes
the same distributions via PyPI Trusted Publishing, publishes the reviewed
GitHub release notes, and deploys that revision's built documentation to
GitHub Pages. Ordinary merges and manual rehearsals never publish a package
or deploy the site.

For a partial failure, inspect the tag, PyPI, GitHub Releases and GitHub
Pages before retrying. Retry only unfinished jobs. If PyPI already has the
files, verify them; don't move the tag or re-upload an existing version.
If only the site deployment failed, rerun that job while the Pages artifact
is available. A superseded release will not overwrite the current site.
