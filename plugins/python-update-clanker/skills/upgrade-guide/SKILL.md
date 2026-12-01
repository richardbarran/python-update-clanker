---
name: upgrade-guide
description: Guide a maintainer through running django-upgrade or pyupgrade, validating the diff, and preparing it for review.
disable-model-invocation: true
---

# Python and Django upgrades

Use the [shared workflow](references/workflow.md) to help the user choose a tool and carry out the upgrade. Point users to `run-pyupgrade` for direct Python upgrades. Mention `run-django-upgrade` only after confirming the target project uses Django.
