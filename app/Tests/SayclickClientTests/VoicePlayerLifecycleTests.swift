import Foundation
import Testing
@testable import SayclickClient

@Test func stoppingBeforeFirstVoicePacketNeedsNoAudioDevice() {
    let voice = VoicePlayer()
    voice.flush()
    voice.stop()
    voice.play(Data())
    voice.stop()
    #expect(!voice.started)
}
