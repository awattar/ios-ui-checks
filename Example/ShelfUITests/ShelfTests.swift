#if targetEnvironment(simulator)
import XCTest

@MainActor
final class ShelfTests: XCTestCase {
    func testLight() throws { try check("light") }
    func testDark() throws { try check("dark", dark: true) }
    func testLargeText() throws { try check("large", enlarged: true) }

    private func check(_ name: String, dark: Bool = false, enlarged: Bool = false) throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(en)", "-AppleLocale", "en_US",
                               "-UIPreferredContentSizeCategoryName",
                               enlarged ? "UICTContentSizeCategoryAccessibilityXL" : "UICTContentSizeCategoryL"]
        if dark { app.launchArguments.append("-darkShelf") }
        app.launch()
        defer { app.terminate() }
        let save = app.buttons["save"]
        checkTarget(save)
        XCTAssertEqual(save.label, "Save to shelf")
        let content = app.descendants(matching: .any)["shelf"]
        XCTAssertGreaterThan(content.frame.minY, app.frame.minY + 24)
        XCTAssertLessThan(content.frame.maxY, app.frame.maxY - 24)
        let heading = app.staticTexts["Reading room"]
        if enlarged { XCTAssertGreaterThan(heading.frame.height, 45) }
        let status = app.staticTexts["status"]
        XCTAssertEqual(status.label, "Available to read")
        XCTAssertLessThan(status.frame.maxY, save.frame.minY)
        captureState("shelf-" + name, in: app, region: content)
        try app.performAccessibilityAudit()
        save.tap()
        XCTAssertTrue(status.wait(for: \.label, toEqual: "Saved to your shelf", timeout: 4))
        XCTAssertEqual(save.label, "Remove from shelf")
        checkTarget(save)
        XCTAssertLessThan(status.frame.maxY, save.frame.minY)
        captureState("saved-" + name, in: app, region: content)
    }
}
#endif
