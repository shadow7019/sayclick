import AVFoundation
import Foundation
import Testing
@testable import SayclickClient

/// Spoken replies: the on-device voice renders real audio for a `say` line.
/// Rendered to buffers with AVSpeechSynthesizer.write, never played.
/// SAYCLICK_REPLY_WAV=<path> also writes the audio to a WAV there, so a
/// speech-to-text check can compare it with the reply text (README: Voice that stays on your Mac).
@Suite struct SpokenReplyTests {
    static let reply = "I typed hello"

    /// Renders `u` and returns (frames, sample rate, peak 0...1).
    @MainActor static func render(_ u: AVSpeechUtterance, to path: String?) async throws -> (frames: Int, rate: Double, peak: Float) {
        let synth = AVSpeechSynthesizer()
        var frames = 0, rate = 0.0
        var peak: Float = 0
        var file: AVAudioFile?
        // Keep the synthesizer alive for asynchronous rendering. Some hosts
        // never deliver a final buffer. A timeout must fail, not wedge SwiftPM.
        defer { withExtendedLifetime(synth) {} }
        let finished = FinishOnce()
        let rendered = await withCheckedContinuation { (done: CheckedContinuation<Bool, Never>) in
            DispatchQueue.global().asyncAfter(deadline: .now() + 12) {
                finished.lock.lock()
                defer { finished.lock.unlock() }
                guard !finished.complete else { return }
                finished.complete = true
                done.resume(returning: false)
            }
            synth.write(u) { buffer in
                finished.lock.lock()
                defer { finished.lock.unlock() }
                guard !finished.complete else { return }
                guard let pcm = buffer as? AVAudioPCMBuffer, pcm.frameLength > 1 else {
                    finished.complete = true  // macOS can end with a zero or one-frame sentinel
                    done.resume(returning: true)
                    return
                }
                frames += Int(pcm.frameLength)
                rate = pcm.format.sampleRate
                if let ch = pcm.floatChannelData?[0] {
                    for i in 0..<Int(pcm.frameLength) { peak = max(peak, abs(ch[i])) }
                } else if let ch = pcm.int16ChannelData?[0] {
                    for i in 0..<Int(pcm.frameLength) { peak = max(peak, abs(Float(ch[i]) / 32768)) }
                }
                if let path {
                    if file == nil {
                        file = try? AVAudioFile(forWriting: URL(fileURLWithPath: path), settings: pcm.format.settings,
                                                commonFormat: pcm.format.commonFormat, interleaved: pcm.format.isInterleaved)
                    }
                    try? file?.write(from: pcm)
                }
            }
        }
        guard rendered else {
            synth.stopSpeaking(at: .immediate)
            throw RenderError.noFinalBufferWithinTwelveSeconds
        }
        return (frames, rate, peak)
    }

    private enum RenderError: Error { case noFinalBufferWithinTwelveSeconds }

    private final class FinishOnce: @unchecked Sendable {
        let lock = NSLock()
        var complete = false
    }

    @MainActor @Test func onDeviceVoiceRendersTheReply() async throws {
        let speech = SystemSpeech()
        #expect(speech.utterance("   ") == nil)  // a blank line is never spoken
        let u = try #require(speech.utterance("  \(Self.reply)\n"))
        #expect(u.speechString == Self.reply)
        let out = ProcessInfo.processInfo.environment["SAYCLICK_REPLY_WAV"]
        let r = try await Self.render(u, to: out)
        try #require(r.rate > 0)
        let seconds = Double(r.frames) / r.rate
        // Three words at normal speed: well under a second is silence or a
        // stub, several seconds a stuck voice.
        #expect(seconds > 0.4 && seconds < 5, "rendered \(seconds) s")
        #expect(r.peak > 0.05, "peak \(r.peak): the audio is not silent")
    }
}
