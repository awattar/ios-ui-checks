import SwiftUI

@main
struct ShelfApp: App {
    var body: some Scene {
        WindowGroup {
            ShelfView()
                .preferredColorScheme(ProcessInfo.processInfo.arguments.contains("-darkShelf") ? .dark : .light)
        }
    }
}

private struct ShelfView: View {
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var saved = false

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    Text("Reading room").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                    if !typeSize.isAccessibilitySize {
                        CoastCover()
                            .aspectRatio(1.75, contentMode: .fit)
                            .clipShape(RoundedRectangle(cornerRadius: 18))
                            .accessibilityHidden(true)
                    }
                    Text("The Quiet Coast").font(.system(.title, design: .serif).bold())
                    Text("A guide to the lighthouses along the shore.")
                        .fixedSize(horizontal: false, vertical: true)
                    Label(saved ? "Saved to your shelf" : "Available to read",
                          systemImage: saved ? "bookmark.fill" : "book")
                        .font(.headline)
                        .accessibilityIdentifier("status")
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .scrollIndicators(.hidden)
            Button {
                saved.toggle()
            } label: {
                Text(saved ? "Remove from shelf" : "Save to shelf")
                    .font(.headline)
                    .frame(maxWidth: .infinity, minHeight: 52)
                    .padding(.horizontal)
                    .padding(.vertical, 6)
                    .background(Color.primary, in: RoundedRectangle(cornerRadius: 16))
                    .foregroundStyle(Color(uiColor: .systemBackground))
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("save")
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .padding(12)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("shelf")
        .padding(12)
        .background(Color(uiColor: .systemBackground))
    }
}

// The fixture is drawn locally so the screenshots never wait on a network image.
private struct CoastCover: View {
    var body: some View {
        Canvas { context, size in
            context.scaleBy(x: size.width / 350, y: size.height / 200)
            let ink = Color(red: 0.06, green: 0.19, blue: 0.26)
            let foam = Color(red: 0.99, green: 0.94, blue: 0.83)
            let blue = Color(red: 0.18, green: 0.48, blue: 0.54)
            let sun = Color(red: 1, green: 0.5, blue: 0.32)
            func box(_ x: CGFloat, _ y: CGFloat, _ width: CGFloat, _ height: CGFloat, _ color: Color) {
                context.fill(Path(CGRect(x: x, y: y, width: width, height: height)), with: .color(color))
            }
            func shape(_ color: Color, _ points: [CGPoint]) {
                var path = Path()
                path.addLines(points)
                path.closeSubpath()
                context.fill(path, with: .color(color))
            }

            box(0, 0, 350, 200, foam)
            context.fill(Path(ellipseIn: CGRect(x: 51, y: 29, width: 106, height: 106)), with: .color(sun))
            box(0, 108, 350, 92, blue)
            for i in 0..<8 {
                let w = CGFloat(74 - i * 8)
                box(104 - w / 2, 114 + CGFloat(i * 6), w, 2, foam.opacity(0.8))
            }
            shape(ink, [.init(x: 0, y: 134), .init(x: 86, y: 173), .init(x: 193, y: 200), .init(x: 0, y: 200)])
            shape(ink, [.init(x: 92, y: 200), .init(x: 181, y: 153), .init(x: 228, y: 105),
                        .init(x: 350, y: 85), .init(x: 350, y: 200)])
            shape(ink, [.init(x: 246, y: 114), .init(x: 255, y: 49),
                        .init(x: 269, y: 49), .init(x: 278, y: 114)])
            box(249, 47, 26, 4, ink)
            box(253, 34, 18, 13, ink)
            box(256, 37, 12, 8, foam)
            shape(ink, [.init(x: 249, y: 34), .init(x: 262, y: 24), .init(x: 275, y: 34)])
            box(260, 66, 4, 9, foam)
        }
    }
}
