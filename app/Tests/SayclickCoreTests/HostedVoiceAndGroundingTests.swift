import Testing
@testable import SayclickCore

@Test func explicitlySelectedHostedSpeechAndGrounder() {
    let gemini = "gemini:gemini-3.1-flash-lite"
    #expect(BrainLaunch.Voice(hosted: gemini).serveArguments == ["--stt", gemini])
    #expect(BrainLaunch.Voice(local: true, hosted: gemini).serveArguments == ["--stt", "whisper-local"])
    #expect(BrainLaunch.Voice(model: "parakeet:v3", hosted: gemini).serveArguments == ["--stt", "parakeet:v3"])
    #expect(BrainLaunch.Voice(hosted: "--invalid").serveArguments.isEmpty)
    #expect(BrainLaunch.Grounding.spec("configured") == nil)
    #expect(BrainLaunch.Grounding.spec("ax-only") == "")
    #expect(BrainLaunch.Grounding.spec(gemini) == gemini)
    #expect(BrainLaunch.Grounding.spec("--invalid") == nil)
    #expect(BrainLaunch.brainKeyAccounts(provider: "NVIDIA NIM", liveProvider: "", speech: gemini).contains("GEMINI_API_KEY"))
}
