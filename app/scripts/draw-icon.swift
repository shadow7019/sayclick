// Generate an original app icon at a fixed pixel size, without external assets.
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

let size = 1024
let space = CGColorSpace(name: CGColorSpace.sRGB)!
let ctx = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8,
                    bytesPerRow: size * 4, space: space,
                    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
func color(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1) -> CGColor {
    CGColor(red: r, green: g, blue: b, alpha: a)
}
// Rounded dark blue tile, with a teal highlight and a white pointer.
let tile = CGPath(roundedRect: CGRect(x: 66, y: 66, width: 892, height: 892),
                  cornerWidth: 210, cornerHeight: 210, transform: nil)
ctx.saveGState()
ctx.addPath(tile)
ctx.clip()
let gradient = CGGradient(colorsSpace: space,
                          colors: [color(0.035, 0.105, 0.19), color(0.035, 0.40, 0.43)] as CFArray,
                          locations: [0, 1])!
ctx.drawLinearGradient(gradient, start: CGPoint(x: 145, y: 125), end: CGPoint(x: 900, y: 920), options: [])
ctx.restoreGState()
ctx.addPath(tile)
ctx.setStrokeColor(color(0.35, 0.85, 0.79, 0.36))
ctx.setLineWidth(7)
ctx.strokePath()

// Speech arcs radiate from the cursor tip, suggesting voice-operated control.
ctx.setStrokeColor(color(0.35, 0.98, 0.83))
ctx.setLineWidth(32)
ctx.setLineCap(.round)
for radius in [CGFloat(108), CGFloat(184)] {
    ctx.addArc(center: CGPoint(x: 360, y: 680), radius: radius,
               startAngle: 0.18, endAngle: 1.36, clockwise: false)
    ctx.strokePath()
}
let cursor = CGMutablePath()
cursor.move(to: CGPoint(x: 320, y: 703))
cursor.addLine(to: CGPoint(x: 695, y: 420))
cursor.addLine(to: CGPoint(x: 532, y: 397))
cursor.addLine(to: CGPoint(x: 608, y: 238))
cursor.addLine(to: CGPoint(x: 521, y: 195))
cursor.addLine(to: CGPoint(x: 446, y: 356))
cursor.addLine(to: CGPoint(x: 321, y: 243))
cursor.closeSubpath()
ctx.setLineJoin(.round)
ctx.setStrokeColor(color(0.035, 0.11, 0.16))
ctx.setLineWidth(18)
ctx.setFillColor(color(0.95, 0.99, 0.99))
ctx.addPath(cursor)
ctx.drawPath(using: .fillStroke)
let image = ctx.makeImage()!
let output = URL(fileURLWithPath: CommandLine.arguments[1])
guard let destination = CGImageDestinationCreateWithURL(output as CFURL, UTType.png.identifier as CFString, 1, nil) else {
    fatalError("Cannot create app icon PNG")
}
CGImageDestinationAddImage(destination, image, nil)
guard CGImageDestinationFinalize(destination) else { fatalError("Cannot save app icon PNG") }
