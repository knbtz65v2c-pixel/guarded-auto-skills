## What this changes

## Why

## Checks

- [ ] `cd plugin && python3 -B -m unittest discover -s tests -v` passes on Python 3.11 or newer
- [ ] `claude plugin validate --strict ./plugin` and `claude plugin validate --strict .` pass
- [ ] a test covers the change (for a guard rule: the command added to `plugin/tests/data/`)
- [ ] no personal strings, e-mail addresses, home directories or temporary paths added
- [ ] every commit is signed off (`git commit -s`, Developer Certificate of Origin, https://developercertificate.org)
- [ ] I keep the copyright of my part and license it under Apache-2.0 (section 5 of `LICENSE`)
