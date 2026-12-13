# Security policy

## Reporting a vulnerability

If you discover a security vulnerability in Entropy42, please report it privately. Do not
open a public issue.

Email: open a [GitHub Security Advisory](https://github.com/nikhilpatidar/entropy42/security/advisories/new)
or contact the maintainer through the repository's GitHub page.

Please include:

- A description of the vulnerability and its impact.
- Steps to reproduce (if applicable).
- Any potential fix or mitigation.

We will acknowledge reports within 48 hours and aim to release a fix within 7 days for
critical issues.

## Scope

- **In scope:** the codec library, selector, CLI, and benchmark export script.
- **Out of scope:** the experiment scripts (they require explicit authorization and are not
  part of the public surface), the website (separate deployment), and third-party datasets.

## Research artifacts

The repository contains research artifacts under `results/` and `datasets/`. These contain
no credentials, API keys, or provider configuration. Trial stores record only token counts,
accuracy scores, and timing -- never prompt contents or model outputs beyond what is needed
for scoring.

The `configs/` directory contains budget configurations for experiment runs. These do not
contain credentials; they specify spending limits and model identifiers.

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | Yes |