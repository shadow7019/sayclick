import Testing
@testable import SayclickClient
@testable import SayclickCore

@MainActor @Suite struct StateFreshnessTests {
    @Test func stationaryStateExpiresButChangesGoImmediately() {
        let s = ClientSession(config: SessionConfig(), overlay: nil)
        var state = ClientState(held: [], frontmostApp: "One", pointerX: 10, pointerY: 20)
        #expect(s.shouldReport(state, now: 0, force: false))
        #expect(!s.shouldReport(state, now: 1, force: false))
        #expect(s.shouldReport(state, now: 2, force: false))
        state.frontmost_app = "Two"
        #expect(s.shouldReport(state, now: 2.1, force: false))
        #expect(s.shouldReport(state, now: 2.2, force: true))
    }

    @Test func focusFromAnotherProcessOrAStalledReadIsOmitted() {
        let s = ClientSession(config: SessionConfig(), overlay: nil)
        s.lastFocus = ("AXButton", "Next", "")
        s.lastFocusPID = 21
        s.lastFocusTime = 10
        #expect(s.focusForReport(pid: 21, now: 10.5)?.title == "Next")
        #expect(s.focusForReport(pid: 22, now: 10.5) == nil)
        #expect(s.focusForReport(pid: nil, now: 10.5) == nil)
        #expect(s.focusForReport(pid: 21, now: 12) == nil)
    }
}
