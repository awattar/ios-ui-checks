import Foundation
import CoreGraphics
import ImageIO

// Reject malformed or unexpectedly large captures before allocating a pixel buffer.
struct Image {
    let width: Int
    let height: Int
    let bytes: [UInt8]

    init(path: String) throws {
        let url = URL(fileURLWithPath: path)
        let attrs = try url.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey, .isSymbolicLinkKey])
        guard attrs.isRegularFile == true, attrs.isSymbolicLink != true,
              let count = attrs.fileSize, count <= 64 * 1024 * 1024,
              let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              CGImageSourceGetType(source) as String? == "public.png",
              CGImageSourceGetCount(source) == 1,
              let props = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              let w = props[kCGImagePropertyPixelWidth] as? Int,
              let h = props[kCGImagePropertyPixelHeight] as? Int,
              (1...8192).contains(w), (1...8192).contains(h), w * h <= 16_777_216,
              let cg = CGImageSourceCreateImageAtIndex(source, 0, nil),
              cg.width == w, cg.height == h,
              let space = CGColorSpace(name: CGColorSpace.sRGB),
              let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                                  bytesPerRow: w * 4, space: space,
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue),
              let data = ctx.data else { throw CocoaError(.fileReadCorruptFile) }
        ctx.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
        guard CGImageSourceGetStatusAtIndex(source, 0) == .statusComplete else {
            throw CocoaError(.fileReadCorruptFile)
        }
        width = w
        height = h
        bytes = Array(UnsafeRawBufferPointer(start: data, count: w * h * 4))
    }
}

func compare(_ before: Image, _ after: Image, tolerance: Int, maxFraction: Double) -> Bool {
    guard before.width == after.width, before.height == after.height else {
        print("Size changed from \(before.width)×\(before.height) to \(after.width)×\(after.height)")
        return false
    }
    var changed = 0
    var bounds = CGRect.null
    for i in stride(from: 0, to: before.bytes.count, by: 4) {
        for c in i..<(i + 4) where abs(Int(before.bytes[c]) - Int(after.bytes[c])) > tolerance {
            changed += 1
            let pixel = i / 4
            bounds = bounds.union(CGRect(x: pixel % before.width, y: pixel / before.width,
                                         width: 1, height: 1))
            break
        }
    }
    let pixels = before.width * before.height
    if Double(changed) > maxFraction * Double(pixels) {
        print("\(changed) of \(pixels) pixels changed. Top-left bounds \(bounds)")
        return false
    }
    return true
}

let args = CommandLine.arguments
do {
    if args.count == 2 {
        _ = try Image(path: args[1])
    } else if args.count == 5, let delta = Int(args[3]), (0..<255).contains(delta),
              let fraction = Double(args[4]), fraction.isFinite, (0..<1).contains(fraction) {
        let before = try Image(path: args[1])
        let after = try Image(path: args[2])
        if !compare(before, after, tolerance: delta, maxFraction: fraction) { exit(1) }
    } else {
        print("Expected a PNG to validate or two PNGs, a channel tolerance and a maximum fraction.")
        exit(2)
    }
} catch {
    print("Could not decode a supported PNG.")
    exit(2)
}
