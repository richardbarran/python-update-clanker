# Writing rules for the plugin

Use plain American English in documentation, skill instructions, questions,
messages and reports. Apply these rules to prose in structured responses,
including the `reason` and `report` fields. Use American spelling in the
plugin's identifiers, comments, docstrings, tests and contributor documentation.
Follow the target project's language conventions when editing its files.

## Style

- Address the reader as “you.” Use active voice and imperative verbs for instructions.
- Express one idea per sentence. Aim for fewer than 20 words per sentence.
- Keep paragraphs short. Omit unnecessary adjectives, introductions and repetition.
- Separate confirmed findings from potential risks. Explain what remains uncertain.
- When developers need to act, tell them what to do and where.
- Define unfamiliar abbreviations on first use.

## Terminology

Follow the repository's [glossary](../../GLOSSARY.md). Use the same term
for the same concept throughout a response.

- Prefer “project.” Use “target project” when you need to distinguish projects.
  Specify “application” or “library” when the distinction matters.
- Update dependencies, including transitive dependencies. Upgrade an application
  when changing its compatibility requirements. Reserve “refresh” for operations
  such as refreshing cached metadata.
- Use “package” for published software and “dependency” for its role in a project.
- Specify the locked, installed or target version when “current” is ambiguous.
  Name the minimum supported version when explaining rewrite choices.
- Review a dependency update. Assess individual aspects of that update.
  Distinguish the review verdict from the developer's decision.
- Confirm facts and choices. Approve, decline or defer proposals.
  Distinguish pre-approval rules from automatic approval for a run.
- Describe a skill execution as a run. Use “pass” for a traversal and “batch”
  for changes handled together. Describe the workflow step instead of the agent's turn.

## Formatting and exact text

- Use sentence case for headings. Number sequential steps. Use bullets for
  unordered items and tables for comparisons or reference material.
- Use relative links between project documents.
- Use backticks for skill names, commands, filenames, configuration keys and
  Python identifiers. Use fenced code blocks for executable examples.
- Distinguish skills, tools and CLI commands. Use their exact names, including
  `run-pyupgrade`, `pyupgrade` and `dependency-update`.
- Preserve required output formats, fields and evidence. Keep package names,
  versions, paths, API identifiers, commands, code, quotations, warnings and
  diagnostic output exact. Use existing interface names until the interfaces change.
