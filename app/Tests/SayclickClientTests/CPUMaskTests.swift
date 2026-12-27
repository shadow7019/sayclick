import CoreVideo
import Foundation
import Testing
@testable import SayclickClient

@Test func cpuMaskOnlyCopiesWindowPixelsAndHidesSecrets() throws {
    let source = try SecureFieldMaskTests.white()
    let area = SecureFieldMaskTests.area
    let safe = [[16, 8, 112, 80]]
    let data = try #require(ScreenCapturer.cpuJPEG(source, visible: safe,
        fields: [SecureFieldMaskTests.field], area: area, quality: 0.9))
    let image = MaskTests.luma(data)
    #expect(image.w == 160 && image.h == 120)
    #expect(image.px[20 * 160 + 60] < 10)
    #expect(image.px[20 * 160 + 110] > 240)
    #expect(image.px[100 * 160 + 110] < 10)
    #expect(image.px[40 * 160 + 4] < 10)
    for invalid in [[], [[-1, 4, 10, 10]], [[12, 2, Int.max, 4]], [[1, 2]], [[1, 2, 160, 120]]] {
        #expect(ScreenCapturer.cpuJPEG(source, visible: invalid, fields: [], area: area, quality: 0.7) == nil)
    }
}
