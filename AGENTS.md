# Working on iOS UI Checks

This repository contains a local simulator test runner. `check.py` selects XCTest methods and verifies the attachments, `Support/UIStateChecks.swift` belongs in UI-test targets, and `Tools/Compare.swift` checks the pixels. `Example/` holds the synthetic Shelf fixture.

- To run or investigate a check, follow [the iOS UI Checks skill](.agents/skills/ios-ui-checks/SKILL.md). Read [SECURITY.md](SECURITY.md) before running another project. Use local CLI tools and XCTest with test data.
- Keep the runner noninteractive. Preserve the existing text interface and the versioned JSON contract in [README.md](README.md#agent-workflow). Route build output to private logs. Call tools with argument lists and a limited environment.
- Run `python3 -m unittest discover -s Tests -v` after runner or comparator changes. Exercise changed CLI paths with the sample on available simulators. For fixture or helper changes, check light, dark and large text at two sizes when available. Describe any missing coverage.
- Keep new references out of Git. Only record when the user explicitly requests it. Report missing references and visual differences separately from build and test errors. Never weaken a comparison or suppress an audit to obtain a pass.
- Inspect staged files for private data. Keep logs, screenshots, result bundles, simulator IDs and real app data local. Running a check grants no permission to upload artifacts or change repository visibility.
