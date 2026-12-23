# Homebrew cask template, filled at release: the Release workflow sets `version`
# and `sha256` (the SHA-256 of Sayclick-macOS.dmg as listed in SHA256SUMS) and
# attaches the filled sayclick.rb to the release. The zero placeholder below
# never matches a real download, so an unfilled cask fails closed.
cask "sayclick" do
  version "0.0.0"
  sha256 "0000000000000000000000000000000000000000000000000000000000000000"

  url "https://github.com/shadow7019/sayclick/releases/download/v#{version}/Sayclick-macOS.dmg",
      verified: "github.com/shadow7019/sayclick/"
  name "Sayclick"
  desc "Open-source voice and screen agent that clicks and types in your apps"
  homepage "https://github.com/shadow7019/sayclick/"

  livecheck do
    url :url
    strategy :github_latest
  end

  depends_on arch: :arm64
  depends_on macos: ">= :sonoma"

  app "Sayclick.app"

  zap trash: [
    "~/.config/sayclick",
    "~/.sayclick",
    "~/Library/Application Support/Sayclick",
    "~/Library/Logs/Sayclick",
    "~/Library/Preferences/ai.sayclick.app.plist",
  ]

  caveats <<~EOS
    Sayclick is not notarized yet. The first time you open it, macOS blocks it:
    open System Settings > Privacy & Security and click Open Anyway.
  EOS
end
