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

## Development policy

Use topic branches and PRs with Conventional Commit messages. Follow the
root [`.development.yaml`](.development.yaml) and the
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

1. Install a repository-scoped GitHub App with **Contents: read/write** and
   **Pull requests: read/write**. Set `RELEASE_APP_CLIENT_ID` as a repository
   variable and `RELEASE_APP_PRIVATE_KEY` as an Actions secret. The app's
   token lets PR events start normal CI. Without it, automated PR preparation
   is skipped; a maintainer can run the prepare command below on a clean
   checkout of `main` and open `release/next` with the two generated files.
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

### Prepare and merge a release PR

The [Prepare release PR workflow](.github/workflows/prepare-release.yml) runs
Python Semantic Release on pushes to `main` or on manual dispatch. For local
preparation, run `uv run --locked --only-group release python ci/release.py
prepare`. The release branch is `release/next`; its PR changes only
`CHANGELOG.md` and `.release.json`. Review the version and edit the notes as
needed. The bot stops rather than replacing edits to the changelog. If `main`
advances, save those edits and refresh the proposal from the new base before
reapplying them. Don't manually edit `.release.json`.

Merging the release PR is the publishing action. The workflow validates the
reviewed plan against the exact merge commit, builds and tests the tagged
version, records that tag, publishes those same distributions via PyPI
Trusted Publishing, and then publishes the reviewed GitHub release notes.
Ordinary PRs, pushes and manual rehearsal never publish to PyPI.

For a partial failure, inspect the tag, PyPI and GitHub Releases before
retrying. Retry only the unfinished jobs. If PyPI already has the files,
verify them and complete only the missing GitHub Release with the reviewed
notes; don't move the tag or re-upload an existing version.
