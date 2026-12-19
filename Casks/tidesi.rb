cask "tidesi" do
  arch arm: "apple-silicon", intel: "intel"

  version "4.1.6"
  sha256 arm:   "889966411334f1bad2dc8ed6d1e698f78d6274f2487941ffdfb24806dca0782d",
         intel: "773b4f7544da59ef68a7f46e81e8966c7bface50bdb8258130570c9bb2eab8b6"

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
