# iOS UI Checks

Run XCTest accessibility audits and compare named screenshots on local iPhone simulators. A small Swift extension captures the state you care about. A Python runner builds the test scheme, verifies the attachments, and invokes a Swift pixel comparator. The example uses only Apple frameworks and the Python standard library.

## Try it with Shelf

Shelf is a small SwiftUI reading list with synthetic content. Its tests open a book, check the Save button's label, size and hittability, capture the content area, run an accessibility audit, tap Save, then verify and capture the saved state. They repeat this sequence in light mode, dark mode and with enlarged text. The illustration renders locally.

Use a Mac with full Xcode selected, Python 3.9 or newer, and an installed iOS Simulator. The sample targets iOS 17 and later. The runner needs an Xcode version with `xcresulttool export attachments`. The tested setup uses Xcode 27.3, iOS 27.3 and Python 3.9.6.

From this directory, choose an available simulator. The first run records six local references. Inspect them before using them to judge a change.

```sh
xcrun simctl list devices available
python3 check.py --device "iPhone 17" --os 27.3 --record
open References/Shelf/iOS-27.3/iPhone-17
python3 check.py --device "iPhone 17" --os 27.3
```

Substitute your installed model and runtime. Repeat `--device` for several sizes. Use the simulator UDID when names are ambiguous. A regular run fails if a reference is missing. To see the comparison fail, temporarily change the book title in the example and rerun without `--record`.

## Add your own screens

1. Read [Security and privacy](SECURITY.md) before running a project. Copy [UIStateChecks.swift](Support/UIStateChecks.swift) into your simulator UI-test target only.
2. Build predictable states with synthetic data. Wait for the expected state before capturing it. Use a stable content element to exclude variable system UI.
3. Put a configuration like this alongside your project. The project path is relative to that file. Use a shared scheme with one test plan.

```json
{
  "project": "Library.xcodeproj",
  "scheme": "Library",
  "target": "LibraryUITests",
  "cases": {
    "LibraryTests/testDetails": ["details"]
  }
}
```

The names above correspond to a UI test like this.

```swift
import XCTest

@MainActor
final class LibraryTests: XCTestCase {
    func testDetails() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launch()
        defer { app.terminate() }
        checkTarget(app.buttons["save"], minimum: 44)
        try app.performAccessibilityAudit()
        let content = app.descendants(matching: .any)["details"]
        captureState("details", in: app, region: content)
    }
}
```

Use a unique capture name beginning with a lowercase ASCII letter, followed by lowercase letters, digits or hyphens, up to 64 characters. Omitting `region` captures the entire app frame. The runner requires an exact match between each configured capture, simulator and test method. Reserve the `check-` attachment prefix for this helper.

```sh
python3 /path/to/ios-ui-checks/check.py --config ./checks.json --device "iPhone 17" --record
python3 /path/to/ios-ui-checks/check.py --config ./checks.json --device "iPhone 17"
```

## Interpret results

- The runner creates a fresh `.ui-checks/run-…` beside the configuration. Each device has a test log, an XCTest result bundle, exported attachments and a `captures` directory. The run also contains build products. Clean up old runs locally when you finish reviewing them.
- References live under `References/<scheme>/iOS-<version>/<simulator-name>/`. Only `--record` replaces them. Every requested test and capture must pass validation first. Each file is replaced individually. Keep a backup before updating an approved set.
- The comparator checks dimensions and premultiplied sRGB pixels, including alpha. A pixel counts as changed if any channel differs by more than `--tolerance` (default 8). The check fails if more than `--max-fraction` (default 0.0001, or 0.01%) change. A failure reports the count and bounding rectangle. For exact pixels use `--tolerance 0 --max-fraction 0`.
- Use identical device settings, locale, font settings, runtime and Xcode build across comparisons. Review actual and expected images before refreshing references. The example covers portrait layout and saves exactly six captures per device.
- Manually check VoiceOver navigation, focus order, clipping, gestures and real-device behavior. A frame measurement is only a proxy for the effective hit area. A passing test cannot establish accessibility compliance.

## Test the runner

```sh
python3 -m unittest discover -s Tests -v
```

These tests compile the Swift comparator and exercise image differences, thresholds, invalid inputs, attachment ownership, path checks and reference preservation without booting a simulator.
