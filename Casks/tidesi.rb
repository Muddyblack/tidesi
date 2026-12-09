cask "tidesi" do
  arch arm: "apple-silicon", intel: "intel"

  version "4.1.4"
  sha256 arm:   "798cf823042475bcce531601ab00afef2b22756decba74d6a261fd8c9031d8fe",
         intel: "3fb4e95ada5d5d4e433d3a6c85c24228b14ff619841a2cf25718725d02e89913"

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
