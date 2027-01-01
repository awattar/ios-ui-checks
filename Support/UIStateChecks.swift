#if os(iOS) && targetEnvironment(simulator)
import UIKit
import XCTest

/// Add this file to an iOS UI-test target only.
@MainActor
extension XCTestCase {
    func checkTarget(_ control: XCUIElement, minimum: CGFloat = 44,
                     file: StaticString = #filePath, line: UInt = #line) {
        guard control.waitForExistence(timeout: 5) else {
            return XCTFail("Missing control", file: file, line: line)
        }
        XCTAssertTrue(control.isHittable, "Control is not hittable", file: file, line: line)
        let frame = control.frame
        XCTAssertGreaterThanOrEqual(min(frame.width, frame.height) + 0.001, minimum,
                                    "Touch target is too small", file: file, line: line)
    }

    /// The optional region is measured in screen points. Fail rather than
    /// accidentally attaching the full application when a region is invalid.
    func captureState(_ name: String, in app: XCUIApplication, region: XCUIElement? = nil,
                      file: StaticString = #filePath, line: UInt = #line) {
        guard name.range(of: #"\A[a-z][a-z0-9-]{0,63}\z"#, options: .regularExpression) != nil else {
            return XCTFail("Use a lowercase screenshot name with letters, digits or hyphens", file: file, line: line)
        }
        let bounds = app.frame
        guard bounds.width > 0, bounds.height > 0, region?.exists != false else {
            return XCTFail("Missing application or capture region", file: file, line: line)
        }
        let frame = region?.frame ?? bounds
        guard !frame.isEmpty, bounds.contains(frame),
              let image = app.screenshot().image.cgImage else {
            return XCTFail("Invalid capture region or image", file: file, line: line)
        }
        let sx = CGFloat(image.width) / bounds.width
        let sy = CGFloat(image.height) / bounds.height
        let rect = CGRect(x: (frame.minX - bounds.minX) * sx, y: (frame.minY - bounds.minY) * sy,
                          width: frame.width * sx, height: frame.height * sy)
        guard let pixels = image.cropping(to: rect.integral),
              let data = UIImage(cgImage: pixels).pngData() else {
            return XCTFail("Could not encode screenshot", file: file, line: line)
        }
        let attachment = XCTAttachment(data: data, uniformTypeIdentifier: "public.png")
        attachment.name = "check-" + name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
#endif
