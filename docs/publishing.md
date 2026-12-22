# Publishing DocuMind Extract

| Setting | Value |
|---|---|
| PyPI distribution | `documind-extract` |
| Python import | `documind_extract` |
| Command | `documind scan` |
| First developer preview | `0.1.0a1` |
| Version source | [pyproject.toml](../pyproject.toml) |
| PyPI description | [PYPI.md](../PYPI.md) |
| Release workflow | [.github/workflows/publish.yml](../.github/workflows/publish.yml) |

Package releases and the scan schema have independent versions. Financial results use schema `1.0`.
Passport and unknown results use schema `1.1`. Earlier local wheels named `documind` belong to the old checkout.
Use a clean output directory for each release. Never upload `dist/*` from a
working copy that contains earlier builds.

## Verify locally

Run in an activated Python 3.11+ environment from the repository root.

```sh
python -m pip install -e '.[dev,server,ocr]' 'twine>=6.2'
python -m benchmarks.frozen
python -m pytest -q tests apps/api/tests
python -m ruff check .
python -m ruff format --check .
python -m mypy src/documind_extract benchmarks
python -m apps.api.schema
python -m build --outdir dist/pypi
python -m twine check --strict dist/pypi/*.whl dist/pypi/*.tar.gz
python -m benchmarks.artifacts dist/pypi --openapi apps/web/openapi.json
(cd dist/pypi && shasum -a 256 -c SHA256SUMS)
```

On Linux, `sha256sum -c SHA256SUMS` also verifies the checksums. The archive
check expects one wheel and one source archive matching the declared version.
It checks the SDK, typed marker, model manifest and frozen inputs. Inspect the
archive lists for private files before the first release.

```sh
python -m zipfile -l dist/pypi/*.whl
tar -tzf dist/pypi/*.tar.gz
for archive in dist/pypi/*.whl dist/pypi/*.tar.gz; do
  envdir=$(mktemp -d)
  python -m venv "$envdir"
  "$envdir/bin/python" -m pip install --no-cache-dir "$archive"
  "$envdir/bin/python" -m pip check
  "$envdir/bin/python" -I tests/verify_install.py
done
```

The release workflow runs the standalone installer on Windows, Linux and
macOS before publishing. The separate `documind-setup` artifact contains
`documind-setup.pyz`. Only the wheel and source archive go to PyPI.

The wheel installs the SDK and CLI. The source distribution also contains
synthetic examples, tests and benchmarks. The web workspace, local documents,
model weights and generated reports stay outside both archives. Review the
[limitations and dependency inventory](release.md) before publishing.

## One-time setup for the personal repository

1. Sign in to the personal GitHub account that administers
   [amyLite/DocuMind](https://github.com/amyLite/DocuMind). In
   [Environments](https://github.com/amyLite/DocuMind/settings/environments)
   create `pypi`, restrict deployments to `main` and configure release approval
   if appropriate. Keep release access limited to trusted maintainers.
2. Sign in to the intended [PyPI account](https://pypi.org/manage/account/publishing/).
   Enable two-factor authentication and add a pending GitHub publisher using
   the exact values below. Enter the workflow filename without its directory.

| PyPI form field | Enter |
|---|---|
| PyPI project name | `documind-extract` |
| Owner | `amyLite` |
| Repository name | `DocuMind` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

[PyPI creates the project on the first successful upload](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).
A pending publisher does not reserve the name. For an existing project, configure
the publisher from that project's settings. Never paste an API token into chat,
the repository or a workflow file.

## Run a dry run or publish

1. Review the version in `pyproject.toml` and the project description. Merge the
   reviewed release commit and workflow into `main` before running them.
2. Open [Publish documind-extract](https://github.com/amyLite/DocuMind/actions/workflows/publish.yml).
   Choose **Run workflow**, select `main` and enter the exact version, e.g.
   `0.1.0a4`. Leave **Publish this version to production PyPI** unchecked for a
   dry run. Ordinary pushes and pull requests never publish.
3. Inspect the test results, version, checksums and `python-distributions`
   artifact. For a public release, run again on the reviewed commit with the
   publish option checked. Verify the commit and build output before approving
   the environment. Only the publish job has permission to request an identity
   token. It downloads the tested wheel and source archive without checking out
   or running project code. See [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/).
4. Check the [PyPI files](https://pypi.org/project/documind-extract/#files)
   against that publishing run's checksums. Verify the exact version in a
   fresh environment. Update the example version for subsequent releases.

```sh
check=$(mktemp -d)
python -m venv "$check/venv"
"$check/venv/bin/python" -m pip install --index-url https://pypi.org/simple 'documind-extract==0.1.0a4'
"$check/venv/bin/python" -I tests/verify_install.py
"$check/venv/bin/documind" scan tests/fixtures/synthetic/clean.pdf
```

If the upload fails, check the project files and workflow logs before retrying.
Use a new version for changed files. Never reuse an uploaded filename or delete
a release to try to replace it.
