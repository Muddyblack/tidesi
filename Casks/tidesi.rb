cask "tidesi" do
  arch arm: "apple-silicon", intel: "intel"

  version "4.1.7"
  sha256 arm:   "34454d3979ca9a8e2cbd051fff2c9c17f48b0dd4b50ee81f1b07507adcbaa777",
         intel: "3563d1e6d179536120f78d8c441700b1307f4805156d92fb011033e788ddef58"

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
