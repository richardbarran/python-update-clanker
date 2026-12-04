# Deprecation recorder

Resolve the packaged script at `../../../bin/scan_deprecations.py` relative to this file. The recorder must run in the same interpreter as the tests. Keep the documented serial command's environment, runner options, and test scope. Adapt its Python entry point to run through the recorder. For example, from the target project's Git root:

```sh
python /path/to/scan_deprecations.py record --output-dir .deprecation-scan-UNIQUE -- -m unittest discover
python /path/to/scan_deprecations.py record --output-dir .deprecation-scan-UNIQUE -- -m pytest -p no:warnings -s
python /path/to/scan_deprecations.py record --output-dir .deprecation-scan-UNIQUE -- testproject/manage.py test
```

Choose a fresh output directory name for each run. The recorder creates that directory. If the test command runs from a subdirectory, use the absolute repository root for `--project-root` and place the output directory under that root.

For pytest, add `-p no:warnings` so pytest's warning capture does not replace the recorder. Preserve documented worker-disabling flags. Unittest test IDs and pytest's current test ID are recorded when available. Explicit warning filters or capture contexts in the tests can affect what reaches the recorder.

When the documented command runs Python in a container, keep its Docker wrapper and run the adapted command inside it. Use existing mounts or copy the recorder into the container and copy the scan directory back to the host. A custom mount is unnecessary. If the command is an opaque wrapper, inspect it for the test entry point. Ask the maintainer to document a compatible invocation if you cannot preserve the wrapper's behavior.

After a successful run, use the same script on the host to render the Markdown:

```sh
python /path/to/scan_deprecations.py report --output-dir .deprecation-scan-UNIQUE \
  --output deprecation-report.md --revision "$(git rev-parse HEAD)" \
  --test-command '<documented serial test command>'
```

The report command requires a successful capture marker and a new output file. For a targeted verification run, use a fresh directory, keep the same serial setup, and pass only the reproducing test IDs. Use the resulting groups to verify the fix. Treat source locations as candidate call sites, and use the full stacks in `warnings.jsonl` when attribution needs investigation.
