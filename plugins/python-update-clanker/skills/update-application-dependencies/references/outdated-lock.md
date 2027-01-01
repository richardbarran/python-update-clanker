# Explain an outdated application lockfile

Use this guidance only when uv explicitly reports that the existing
`uv.lock` needs updating during a baseline check or locked export.
A missing file, stale approval, invalid configuration or resolver failure
alone does not establish this. Keep the original handling for other errors.

Stop the affected workflow. Do not repair the lockfile, request approval
to repair it or continue automatically. This applies even with automatic
approval enabled. Preserve existing work and report earlier edits separately.

Explain that the lockfile no longer matches the project's requirements or
uv settings. Name the cause when the diagnostic or project diff establishes
it. Otherwise give a possible example, such as a changed dependency declaration
or `exclude-newer` setting. Do not assume dependency versions will stay the same.

Tell the developer to run these commands from the application root:

```sh
uv lock
git diff -- uv.lock
```

Ask them to review the changes and retry the interrupted skill when satisfied.
State that the failed check left the project files unchanged only if verified.
