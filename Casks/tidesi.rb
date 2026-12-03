cask "tidesi" do
  arch arm: "apple-silicon", intel: "intel"

  version "4.1.3"
  sha256 arm:   "458e8bfe8a2330ebc22a9d20a7f64b98771622dec66c8438d86bcff0d9de64d1",
         intel: "614b93bbf31a40aede448ccd6e897ad14ebc1b1f9f77cb76fadb16b09c6f4490"

  url "https://github.com/Muddyblack/tidesi/releases/download/v#{version}/tidesi-macos-#{version}-#{arch}.dmg"
  name "tideSI"
  desc "Menu bar monitor for AI provider usage limits"
  homepage "https://github.com/Muddyblack/tidesi"

  livecheck do
    url :url
    strategy :github_latest
  end

  depends_on macos: ">= :ventura"

  app "tideSI.app"

  zap trash: [
    "~/.cache/tidesi",
    "~/.config/tidesi",
    "~/.local/share/tidesi",
  ]

  caveats <<~EOS
    tideSI is not notarized yet. If macOS blocks the first launch, choose
    Open Anyway in System Settings > Privacy & Security.
  EOS
end
