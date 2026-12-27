# Repeating a rewrite with reviewed wheels

The pyupgrade and django-upgrade wrappers install their tools in temporary pipx
environments. By default pipx resolves the tool and its dependencies at run
time. `--tool-version` selects the tool release. It leaves `tokenize-rt` free
to change. The plugin's uv lock covers neither of these pipx installations.

For a repeatable rewrite, use the pip backend with a local constraints file
that identifies each reviewed wheel by URL and SHA-256. This is optional.
Private mirrors and other explicitly requested tool versions remain supported
by the normal wrapper commands.

## Example with pipx and pip

Use a trusted directory outside the checkout. Obtain the reviewed wheels from
your usual index. Verify each digest against the reviewed release before use.
The following example uses the December 2026 audit snapshot. Adjust the
absolute file URLs to point to your copies. Use the Python version **running
the tool** to select the pyupgrade wheel, independently of the rewrite target.

For Python 3.11 and later, save these lines as `wheels.txt`.

```text
pyupgrade @ file:///opt/reviewed/pyupgrade-3.22.0-py2.py3-none-any.whl#sha256=98c87952345cca4dec6589436b9c1e4b2e8c09617f41aa1582fb448728201024
django-upgrade @ file:///opt/reviewed/django_upgrade-1.33.0-py3-none-any.whl#sha256=47680dc3132832450674c1d76d176f8715b8d6a94d34137e5f32711ae164fc3d
tokenize-rt @ file:///opt/reviewed/tokenize_rt-6.2.0-py2.py3-none-any.whl#sha256=a152bf4f249c847a66497a4a95f63376ed68ac6abf092a2f7cfb29d044ecff44
```

For Python 3.10, replace the pyupgrade line with this one.

```text
pyupgrade @ file:///opt/reviewed/pyupgrade-3.21.2-py2.py3-none-any.whl#sha256=2ac7b95cbd176475041e4dfe8ef81298bd4654a244f957167bd68af37d52be9f
```

Run the following from the target checkout. Set `plugin` to the absolute
plugin root. The first example lists Django fixers. The second rewrites
tracked Python files and requires a clean checkout.

```sh
PIPX_DEFAULT_BACKEND=pip PIP_CONSTRAINT=/opt/reviewed/wheels.txt \\
  python3 "$plugin/bin/django_upgrade.py" --list-fixers --tool-version 1.33.0
PIPX_DEFAULT_BACKEND=pip PIP_CONSTRAINT=/opt/reviewed/wheels.txt \\
  python3 "$plugin/bin/pyupgrade.py" 3.10 --tool-version 3.22.0
```

Use `--tool-version 3.21.2` with the Python 3.10 wheel. Keep the same constraints
and interpreter for every resumed run. Stop if your backend ignores the
constraints or your environment already requires an incompatible constraints file.

## Verification and limits

Tests used Ubuntu pipx 1.8.0 with its pip backend, local wheels and disabled
index access. pyupgrade ran on Python 3.10 and 3.14. django-upgrade listed
fixers on 3.14. Deliberately changing the tool digest or the dependency digest
caused installation to fail before the rewrite. In contrast, passing a regular
`--hash` requirements file as a constraint failed because pipx also passed the
tool as an unhashed command-line requirement.

This procedure covers the named wheels only. It does not lock pipx's shared
installer environment or constrain new dependencies introduced by other
releases. Recheck the dependency tree and hashes before changing versions.
The [pipx uv backend](https://pipx.pypa.io/latest/how-to/use-uv-backend.html)
has different configuration semantics. The example explicitly selects pip
on versions with backend selection. See also [pip's hash checking guidance](https://pip.pypa.io/en/stable/topics/secure-installs/).
