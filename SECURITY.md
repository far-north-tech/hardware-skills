# Security policy

Please report security problems privately, not in a public issue: use **Report a vulnerability** on the repository's
[Security tab](https://github.com/far-north-tech/hardware-review-skill/security/advisories/new). Include what you
found, how to reproduce it and what it affects.

The skill runs Python scripts on the KiCad project it is pointed at, and on files the user gives it (placement files,
the fab's returned CAM files). Problems in scope include a crafted board or order file that makes a script run code,
write outside the project's folder or read files it should not.

Only the latest commit on `main` is supported.
