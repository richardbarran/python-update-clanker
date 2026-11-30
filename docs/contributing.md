# Contributing

## Local development

To install from a local checkout, register its absolute path as the marketplace source.

```sh
codex plugin marketplace add /absolute/path/to/python-update-clanker
codex plugin add python-update-clanker@python-maintenance
```

## Validation

Run the wrapper's integration tests without network access or installed upgrade
tools:

```sh
python3 -m unittest discover -s tests -v
```
