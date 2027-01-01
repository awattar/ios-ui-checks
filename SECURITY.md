# Security and privacy

## Before running a check

Run only projects, schemes and test targets you trust in a workspace you control. Xcode can run build phases, plugins and tests with your account's permissions. Review changes to the project, helper, runner and test dependencies first. Use an isolated environment without credentials for unfamiliar code.

The runner uses argument lists for subprocesses and forwards a limited set of environment variables. It inherits the tool search path and home directory. It does not sandbox Xcode, control the keychain, enforce network isolation or protect against an actively modified workspace. Use a trusted toolchain and a dedicated simulator without personal accounts, notifications or real customer data.

## Protect test data

Screenshots and test output can reveal private text, system UI, device identifiers, local paths and logs. A region limits the named attachment. XCTest may also collect full screenshots and diagnostics independently. Inspect the entire result bundle before sharing any portion.

Keep the following entries in the ignore file of **each project** that uses the runner.

```gitignore
.ui-checks/
References/
DerivedData/
*.xcresult/
*.xctestrun
```

The example keeps artifacts on the Mac. It has no upload step or third-party packages. Ignore rules have no effect on files already tracked. Review the staged file list and prior commits before sharing a repository. Use synthetic references only. If a secret is exposed, revoke it promptly and remove it from any distributed copies and history.

The runner rejects unsafe capture names, symlinks in checked paths, mismatched devices and unexpected attachments with the reserved prefix. The comparator accepts single-image PNGs up to 64 MiB, 8,192 pixels per side and 16,777,216 pixels overall. Use locally generated files from a trusted run.

## Report a problem

Contact the maintainer privately. Include the affected commit, tool versions and a minimal synthetic example. Keep personal information, secrets, screenshots and raw test logs out of public issues.
