cask "tidesi" do
  arch arm: "apple-silicon", intel: "intel"

  version "4.1.5"
  sha256 arm:   "dbd76bf685fda12f9c7d7d5d87b3589112429417800bc94e58a24934ffd76e93",
         intel: "255c06171190b1cce297313bc179ea2739fe9b6d544f2f94848d9783666f0658"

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
