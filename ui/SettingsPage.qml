import QtQuick
import "theme" as Appearance
import QtQuick.Layouts
import "studio"
import "studio/Theme.js" as Theme
import "js/FeatureTabs.js" as FeatureTabs
import "js/OpenCodeUsage.js" as UsageFormat
import "js/Tone.js" as Tone

// Settings, in the studio design of the Glassy System Monitor and Audio
// Visualizer: a sidebar of sections beside glass cards of described rows. Where
// the host gives it room (the popup widens while settings are open) the
// sections sit in a sidebar; in a narrow popup they become one scrolling row of
// tabs above the same cards. Everything is persisted through
// shell.setSetting()/saveSettings() into the JSON config the backend reads.
//
// Shared by the Plasma widget, the Quickshell panel and the desktop tray app,
// so nothing here imports a host: the shell hands over its screen names, and
// says through pillControls / interpreterControls / autostartAvailable /
// trayOptions which rows apply.
ColumnLayout {
    id: page

    property var shell
    // Which section is on screen. Session-only on purpose: the page always
    // opens on Providers, the section people come here for.
    property string section: shell && shell.settingsSection ? shell.settingsSection : "providers"
    // The popup's header names the section, so it is told which one is open.
    onSectionChanged: if (shell && shell.settingsSection !== section)
        shell.settingsSection = section

    // Data → History: the days "Delete older" keeps, and the armed state of
    // the two-step "Delete all".
    property int pruneDays: 30
    property bool confirmClear: false

    // Settings → Providers: "list", "add" (the search) or "detail" (one
    // provider's page). Session-only, like the section.
    property string providerFocus: ""

    function showProvider(id) {
        page.providerFocus = id;
        page.shell.settingsProviderView = "detail";
    }

    function providerEntry(id) {
        var all = page.shell.allProviders || [];
        for (var i = 0; i < all.length; i++)
            if (all[i].id === id)
                return all[i];
        return null;
    }

    readonly property bool wide: width >= 600
    readonly property color accent: Theme.brand

    // Icons are SVG paths on a 24 x 24 grid.
    readonly property var sections: [
        {
            id: "providers",
            label: shell.i18n("Providers"),
            icon: "M12 3l8 4.5v9L12 21l-8-4.5v-9zM12 12l8-4.5M12 12v9M12 12L4 7.5"
        },
        {
            id: "local",
            label: shell.i18n("Local Models"),
            icon: "M4 5h16v11H4zM8 20h8M12 16v4"
        },
        {
            id: "panel",
            // Without a pill there is no panel to set up, only the chart.
            label: shell.pillControls ? shell.i18n("Panel") : shell.i18n("Display"),
            icon: "M4 5h16v5H4zM4 14h7v6H4zM15 14h5v6h-5z"
        },
        {
            id: "appearance",
            label: shell.i18n("Appearance"),
            icon: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0zM12 3a9 9 0 0 0 0 18z"
        },
        {
            id: "alerts",
            label: shell.i18n("Alerts"),
            icon: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4M12 3v2"
        },
        {
            id: "data",
            label: shell.i18nc("settings tab", "Data"),
            icon: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"
        },
        {
            id: "advanced",
            label: shell.i18n("Advanced"),
            icon: "M4 7h10M18 7h2M4 17h2M10 17h10M14 4v6M6 14v6"
        },
        {
            id: "info",
            label: shell.i18n("Info"),
            dotTip: shell.updateAvailable === true ? shell.i18n("Update available") : "",
            icon: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v6M12 7.5v.5"
        }
    ]

    spacing: 14

    // The hours of a day, as the user's language writes them.
    readonly property var hours: {
        var out = [];
        for (var h = 0; h < 24; h++)
            out.push([h, page.shell.formatTime(new Date(2001, 0, 1, h).getTime())]);
        return out;
    }

    function money(value) {
        return FeatureTabs.formatMoney(value);
    }

    // "12.4M tokens in 30 days · updated 5 Jan, 14:00" for one machine.
    function machineText(machine) {
        var tokens = 0;
        for (var i = 0; i < machine.days.length; i++)
            tokens += machine.days[i].tokens;
        var parts = [page.shell.i18n("%1 tokens in 30 days", UsageFormat.compactTokens(tokens))];
        if (machine.updatedAt > 0)
            parts.push(page.shell.i18n("updated %1", page.shell.formatDayTime(machine.updatedAt * 1000)));
        return parts.join(" · ");
    }

    // [[value, label], …] from parallel arrays.
    function zip(values, labels) {
        return values.map(function (v, i) {
            return [v, labels[i]];
        });
    }

    // The entry of `values` nearest to `current`, for settings stored as a
    // number but picked from a short list.
    function nearest(values, current) {
        var best = values[0];
        for (var i = 1; i < values.length; i++)
            if (Math.abs(values[i] - current) < Math.abs(best - current))
                best = values[i];
        return best;
    }

    function pricingMessage() {
        var status = page.shell.pricingStatus || "";
        if (page.shell.pricingLoading === true)
            return page.shell.i18n("Refreshing pricing…");
        if (status === "refreshed")
            return page.shell.i18n("Pricing updated.");
        if (status === "stale-good")
            return page.shell.i18n("Pricing refresh failed; using saved rates.") + (page.shell.pricingError ? " " + page.shell.pricingError : "");
        if (status === "no-cache")
            return page.shell.pricingError || page.shell.i18n("No pricing rates available; try again.");
        return page.shell.pricingError || "";
    }

    function pricingMessageColor() {
        var status = page.shell.pricingStatus || "";
        if (status === "no-cache" || (status === "" && page.shell.pricingError !== ""))
            return Theme.bad;
        if (status === "stale-good")
            return Theme.warn;
        if (status === "refreshed")
            return Theme.ok;
        return Tone.c(Appearance.Palette, Theme.text);
    }

    // Narrow: the sections as a row of tabs above the cards.
    StudioNav {
        Layout.fillWidth: true
        visible: !page.wide
        horizontal: true
        entries: page.sections
        currentId: page.section
        accent: page.accent
        onSelected: id => page.section = id
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 20

        StudioNav {
            visible: page.wide
            Layout.preferredWidth: 156
            Layout.alignment: Qt.AlignTop
            entries: page.sections
            currentId: page.section
            accent: page.accent
            onSelected: id => page.section = id
        }

        // One section at a time; invisible ones take no room in the layout.
        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            spacing: 0

            // ── Providers ────────────────────────────────────────────────
            // Three views of one section: the providers that are on, a search to
            // add another, and one provider's own page.
            Column {
                Layout.fillWidth: true
                visible: page.section === "providers"
                spacing: 12

                ProviderList {
                    visible: page.shell.settingsProviderView === "list"
                    shell: page.shell
                    onAddRequested: page.shell.settingsProviderView = "add"
                    onOpened: id => page.showProvider(id)
                }

                ProviderPicker {
                    visible: page.shell.settingsProviderView === "add"
                    shell: page.shell
                    onBack: page.shell.settingsProviderView = "list"
                    onChosen: id => {
                        page.shell.setSetting("providers", id, true);
                        page.shell.refresh();
                        page.showProvider(id);
                    }
                }

                ProviderDetail {
                    visible: page.shell.settingsProviderView === "detail"
                    shell: page.shell
                    provider: page.providerEntry(page.providerFocus)
                    onBack: page.shell.settingsProviderView = "list"
                }
            }

            // ── Local Models ─────────────────────────────────────────────
            Column {
                Layout.fillWidth: true
                visible: page.section === "local"
                spacing: 14

                StudioCard {
                    title: page.shell.i18n("Local Models")
                    caption: page.shell.i18n("Token counters reflect usage since server start. GPU VRAM tracking is enabled automatically where supported.")

                    StudioRow {
                        label: page.shell.i18n("Local Models")
                        desc: page.shell.i18n("Monitor Ollama, vLLM, or llama.cpp servers")
                        dot: "#38bdf8"
                        StudioSwitch {
                            checked: page.shell.providerEnabled("selfhosted")
                            onToggled: on => {
                                page.shell.setSetting("providers", "selfhosted", on);
                                page.shell.refresh();
                            }
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Server URLs")
                        desc: page.shell.i18n("Separate multiple endpoints with commas. Leave empty to auto-discover Ollama (:11434), vLLM (:8000), and llama.cpp (:8080).")
                        full: true
                        StudioField {
                            width: parent.width
                            value: page.shell.settings.selfhostedEndpoint || ""
                            placeholder: page.shell.i18n("e.g. http://127.0.0.1:11434, http://127.0.0.1:8000")
                            onCommitted: v => {
                                page.shell.setSetting2("selfhostedEndpoint", v);
                                page.shell.refresh();
                            }
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Engine")
                        StudioSelect {
                            options: [["auto", "auto"], ["ollama", "ollama"], ["vllm", "vllm"], ["llama.cpp", "llama.cpp"]]
                            value: page.shell.settings.selfhostedEngine || "auto"
                            onChosen: v => {
                                page.shell.setSetting2("selfhostedEngine", v);
                                page.shell.refresh();
                            }
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Bearer Token (optional)")
                        StudioField {
                            secret: true
                            width: 220
                            value: (page.shell.settings.keys && page.shell.settings.keys.selfhosted) || ""
                            placeholder: page.shell.i18n("Optional auth token")
                            onCommitted: v => {
                                page.shell.setSetting("keys", "selfhosted", v);
                                page.shell.refresh();
                            }
                        }
                    }
                }
            }

            // ── Panel & views ────────────────────────────────────────────
            Column {
                Layout.fillWidth: true
                visible: page.section === "panel"
                spacing: 14

                StudioCard {
                    title: page.shell.i18n("Views")
                    caption: page.shell.i18n("Optional tabs that sit ahead of your providers in the popup.")

                    Repeater {
                        model: [
                            {
                                id: "overview",
                                label: page.shell.i18n("Overview"),
                                help: page.shell.i18n("All enabled providers at a glance"),
                                accent: "#38bdf8"
                            },
                            {
                                id: "spend",
                                label: page.shell.i18n("Usage & Spend"),
                                help: page.shell.i18n("Combined cost figures across providers"),
                                accent: "#34d399"
                            },
                            {
                                id: "sessions",
                                label: page.shell.i18n("Sessions"),
                                help: page.shell.i18n("Recent local agent sessions (no transcripts)"),
                                accent: "#a78bfa"
                            }
                        ]

                        StudioRow {
                            required property var modelData
                            label: modelData.label
                            desc: modelData.help
                            dot: modelData.accent
                            StudioSwitch {
                                checked: {
                                    var v = page.shell.settings[modelData.id + "Enabled"];
                                    if (modelData.id === "sessions")
                                        return v === true;
                                    return v !== false;
                                }
                                onToggled: on => page.shell.setSetting2(modelData.id + "Enabled", on)
                            }
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("General")

                    StudioRow {
                        label: page.shell.i18n("Language")
                        dot: "#38bdf8"
                        StudioSelect {
                            // "" follows the system and "en" is the untranslated source; the
                            // rest are whichever translate/*.po catalogs exist, so a new one
                            // shows up here without touching this file.
                            options: {
                                var v = ["", "en"];
                                var langs = page.shell.availableLanguages || [];
                                for (var i = 0; i < langs.length; i++)
                                    if (v.indexOf(langs[i]) === -1)
                                        v.push(langs[i]);
                                return v.map(function (code) {
                                    if (code === "")
                                        return [code, page.shell.i18n("System default")];
                                    if (code === "en")
                                        return [code, "English"];
                                    var name = Qt.locale(code).nativeLanguageName;
                                    return [code, name ? name.charAt(0).toUpperCase() + name.slice(1) : code];
                                });
                            }
                            value: page.shell.settings.language || ""
                            onChosen: v => page.shell.setSetting2("language", v)
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Usage chart")
                        dot: Theme.warn
                        StudioSwitch {
                            checked: page.shell.settings.showChart !== false
                            onToggled: on => page.shell.setSetting2("showChart", on)
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Pace marker")
                        desc: page.shell.i18n("A tick on each usage bar where an even pace through its window would be now.")
                        dot: Tone.isLight(Appearance.Palette) ? "#64748b" : "#e2e8f0"
                        StudioSwitch {
                            checked: page.shell.settings.showPace !== false
                            onToggled: on => page.shell.setSetting2("showPace", on)
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Show what is left")
                        desc: page.shell.i18n("Percentages and bars count down what is left instead of counting up what is used. Colours stay the same.")
                        dot: "#34d399"
                        StudioSwitch {
                            checked: page.shell.settings.showLeft === true
                            onToggled: on => page.shell.setSetting2("showLeft", on)
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Weekly recap")
                        desc: page.shell.i18n("A card about the week that ended, on the Overview tab until you dismiss it.")
                        dot: "#38bdf8"
                        StudioSwitch {
                            checked: page.shell.settings.weeklyRecap !== false
                            onToggled: on => page.shell.setSetting2("weeklyRecap", on)
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("Pill")
                    visible: page.shell.pillControls || page.shell.trayOptions

                    StudioRow {
                        // TRANSLATORS: the small rounded usage readout floating on the desktop edge
                        label: page.shell.i18n("Pill")
                        visible: page.shell.pillControls
                        dot: Tone.isLight(Appearance.Palette) ? "#64748b" : "#e2e8f0"
                        StudioSelect {
                            options: page.zip(["always", "hover", "tray"], [page.shell.i18n("Always"), page.shell.i18n("Edge hover"), page.shell.i18n("Tray only")])
                            value: page.shell.settings.pillMode || "always"
                            onChosen: v => page.shell.setSetting2("pillMode", v)
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Position")
                        dot: "#7dd3fc"
                        StudioSelect {
                            options: page.zip(["top-left", "top-center", "top-right", "bottom-left", "bottom-center", "bottom-right", "free"], [page.shell.i18n("Top left"), page.shell.i18n("Top center"), page.shell.i18n("Top right"), page.shell.i18n("Bottom left"), page.shell.i18n("Bottom center"), page.shell.i18n("Bottom right"), page.shell.i18n("Free move")])
                            value: page.shell.trayOptions ? (page.shell.settings.desktopPillPlacement || "free") : (page.shell.settings.position || "top-right")
                            onChosen: v => {
                                if (page.shell.trayOptions)
                                    page.shell.setSetting2("windowsTaskbar", false);
                                page.shell.setSetting2(page.shell.trayOptions ? "desktopPillPlacement" : "position", v);
                            }
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Monitor")
                        visible: page.shell.pillControls
                        dot: "#a78bfa"
                        StudioSelect {
                            // The connected outputs are appended live, so the list reflects what is
                            // actually plugged in; a saved name that has since been unplugged still
                            // shows as the current value and keeps working when it comes back.
                            options: {
                                var o = [["focused", page.shell.i18n("Follow focus")], ["all", page.shell.i18n("All monitors")]];
                                var screens = page.shell.screenNames || [];
                                for (var i = 0; i < screens.length; i++)
                                    o.push([screens[i], screens[i]]);
                                var mode = page.shell.monitorMode;
                                if (mode !== "focused" && mode !== "all" && screens.indexOf(mode) === -1)
                                    o.push([mode, mode]);
                                return o;
                            }
                            value: page.shell.monitorMode
                            onChosen: v => page.shell.setSetting2("monitor", v)
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("Panel rotation")
                    caption: page.shell.pinnedTabs.length > 0 ? page.shell.i18np("%1 provider pinned. With several pinned, the panel shows them side by side, or one at a time when rotation is on.", "%1 providers pinned. With several pinned, the panel shows them side by side, or one at a time when rotation is on.", page.shell.pinnedTabs.length) : page.shell.i18n("Pin a provider with the pin on its tab to keep it on the panel whatever the popup shows.")

                    StudioRow {
                        label: page.shell.i18n("Panel rotation")
                        dot: "#fbbf24"
                        StudioSelect {
                            options: page.zip([0, 30, 60, 120, 300, 600], [page.shell.i18n("Off"), page.shell.i18n("30 seconds"), page.shell.i18n("1 minute"), page.shell.i18n("2 minutes"), page.shell.i18n("5 minutes"), page.shell.i18n("10 minutes")])
                            value: page.shell.panelRotationSec
                            onChosen: v => page.shell.setSetting2("panelRotationSec", v)
                        }
                    }
                }

                // The desktop tray app's own display choices (hosts/desktop/app.py,
                // tray_entries); a shell with a real panel has none of them.
                StudioCard {
                    title: page.shell.i18n("Tray")
                    visible: page.shell.trayOptions === true
                    caption: page.shell.i18n("Logo and percent reads like the panel pill; the tray gives every icon the same square, so each value is two icons. The floating pill is the panel's own pill in a small window: drag it anywhere, click it for this popup.")

                    StudioRow {
                        label: page.shell.i18n("Tray")
                        dot: "#34d399"
                        StudioSelect {
                            options: page.zip(["icons", "numbers", "ring"], [page.shell.i18n("Logo and percent"), page.shell.i18n("Numbers"), page.shell.i18n("Ring")])
                            value: page.shell.settings.trayStyle || "icons"
                            onChosen: v => page.shell.setSetting2("trayStyle", v)
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Floating pill")
                        dot: "#f472b6"
                        StudioSwitch {
                            checked: page.shell.settings.floatingPill === true
                            onToggled: on => page.shell.setSetting2("floatingPill", on)
                        }
                    }
                }
            }

            // ── Appearance ───────────────────────────────────────────────
            Column {
                Layout.fillWidth: true
                visible: page.section === "appearance"
                spacing: 14

                StudioCard {
                    title: page.shell.i18n("Popup glass")

                    // Light or dark popup (AppState.light, ui/js/Tone.js). Not on
                    // Plasma, where the popup follows the Plasma theme's dialog.
                    StudioRow {
                        // TRANSLATORS: light or dark look of the popup
                        label: page.shell.i18n("Theme")
                        desc: page.shell.i18n("Auto follows the system's light or dark appearance.")
                        dot: "#cbd5e1"
                        visible: !page.shell.appearanceFollowsHost
                        StudioSeg {
                            options: [["auto", page.shell.i18n("Auto")], ["light", page.shell.i18n("Light")], ["dark", page.shell.i18n("Dark")]]
                            value: page.shell.settings.appearance || "auto"
                            onChosen: v => page.shell.setSetting2("appearance", v)
                        }
                    }

                    // The tint is laid over the popup on every host, Plasma
                    // included. Glass opacity and frost are this popup's own
                    // fill; on Plasma the frame is the background, so only
                    // those two are not offered there.
                    StudioRow {
                        label: page.shell.i18n("Popup tint")
                        dot: page.shell.settings.popupBgColor || "#64748b"
                        Row {
                            spacing: 12
                            // A few presets; any #rrggbb can be typed in the field.
                            StudioSwatches {
                                width: 6 * 20 + 5 * 8
                                anchors.verticalCenter: parent.verticalCenter
                                swatches: ["#000000", "#1e3a8a", "#4c1d95", "#134e4a", "#831843", "#78350f"]
                                value: page.shell.settings.popupBgColor || "#000000"
                                onActivated: v => page.shell.setSetting2("popupBgColor", v)
                            }
                            StudioField {
                                width: 88
                                hex: true
                                mono: true
                                value: page.shell.settings.popupBgColor || "#000000"
                                onCommitted: v => page.shell.setSetting2("popupBgColor", v)
                            }
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Glass opacity")
                        desc: page.shell.i18n("How solid the popup's glass is: lower lets the desktop (and the blur, if on) show through.")
                        dot: Tone.isLight(Appearance.Palette) ? "#64748b" : "#cbd5e1"
                        visible: !page.shell.backgroundStyleAvailable
                        StudioPercent {
                            from: 0.2
                            value: page.shell.settings.popupGlassOpacity === undefined ? 1 : Number(page.shell.settings.popupGlassOpacity)
                            onChosen: v => page.shell.setSetting2("popupGlassOpacity", v)
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Tint strength")
                        desc: page.shell.i18n("How much of the tint colour is laid over the glass.")
                        dot: Tone.isLight(Appearance.Palette) ? "#64748b" : "#94a3b8"
                        StudioPercent {
                            value: Number(page.shell.settings.popupBgOpacity || 0)
                            onChosen: v => page.shell.setSetting2("popupBgOpacity", v)
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Frost")
                        desc: page.shell.i18n("A milky, grainy frosted look over the glass; keeps text readable over a busy desktop. Pairs well with Blur.")
                        dot: Tone.isLight(Appearance.Palette) ? "#64748b" : "#e2e8f0"
                        visible: !page.shell.backgroundStyleAvailable
                        StudioPercent {
                            value: Number(page.shell.settings.popupFrost || 0)
                            onChosen: v => page.shell.setSetting2("popupFrost", v)
                        }
                    }
                    StudioRow {
                        // TRANSLATORS: the compositor (KWin or Hyprland) blurs what is behind the popup
                        label: page.shell.i18n("Blur")
                        desc: page.shell.systemBlur === true ? page.shell.i18n("macOS blurs the desktop behind the popup, in the popup's light or dark.") : page.shell.compositorGlassAvailable === true ? page.shell.i18n("Hyprland blurs the desktop behind the popup; the widget adds the layer rule itself.") : page.shell.backgroundStyleApplies ? page.shell.i18n("KWin blurs the desktop behind the widget.") : page.shell.backgroundStyleAvailable ? page.shell.i18n("In a panel, Plasma draws this popup with your Plasma theme: KWin blurs it when the Blur desktop effect is on and the theme's dialog background is translucent.") : page.shell.i18n("This app has no blur of its own; it is drawn by Hyprland or Plasma.")
                        dot: "#7dd3fc"
                        // Plasma: the widget's background hint, translucent (2,
                        // which KWin blurs) or the standard flat dialog (1).
                        // The old "native" choice (0) looked no different, so it
                        // reads as off here. Only on the desktop: a panel
                        // popup ignores the hint (backgroundStyleApplies).
                        StudioSwitch {
                            enabled: page.shell.compositorGlassAvailable === true || page.shell.backgroundStyleApplies === true
                            // macOS: always on, nothing to switch (systemBlur).
                            checked: page.shell.systemBlur === true || (page.shell.compositorGlassAvailable === true ? page.shell.settings.compositorGlass === true : Number(page.shell.settingValue("backgroundHints")) === 2)
                            onToggled: on => {
                                if (page.shell.compositorGlassAvailable === true)
                                    page.shell.setSetting2("compositorGlass", on);
                                else
                                    page.shell.setSetting2("backgroundHints", on ? 2 : 1);
                            }
                        }
                    }
                    StudioRow {
                        // TRANSLATORS: what is drawn faintly behind the popup's content
                        label: page.shell.i18n("Decoration")
                        dot: page.shell.activeAccent
                        StudioSelect {
                            options: [[0, page.shell.i18n("Accent glow")], [1, page.shell.i18n("Provider logo")], [2, page.shell.i18n("None")]]
                            value: Math.max(0, Math.min(2, Number(page.shell.settings.popupDecoration === undefined ? 1 : page.shell.settings.popupDecoration)))
                            onChosen: v => page.shell.setSetting2("popupDecoration", v)
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("Colours")

                    StudioRow {
                        label: page.shell.i18n("Theme accent")
                        desc: page.shell.i18n("Use the system accent colour")
                        dot: "#38bdf8"
                        visible: page.shell.themeAccentAvailable
                        StudioSwitch {
                            checked: page.shell.settings.themeAccent === true
                            onToggled: on => page.shell.setSetting2("themeAccent", on)
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Card background")
                        desc: page.shell.i18n("Colour of the cards inside the popup, and how opaque they are: lower is more see-through.")
                        dot: page.shell.settings.cardBgColor || "#100a1a"
                        Row {
                            spacing: 12
                            StudioField {
                                width: 88
                                hex: true
                                mono: true
                                value: page.shell.settings.cardBgColor || "#100a1a"
                                onCommitted: v => page.shell.setSetting2("cardBgColor", v)
                            }
                            StudioPercent {
                                value: page.shell.settings.cardBgOpacity === undefined ? 0.1 : Number(page.shell.settings.cardBgOpacity)
                                onChosen: v => page.shell.setSetting2("cardBgOpacity", v)
                            }
                        }
                    }
                }
            }

            // ── Alerts & budget ──────────────────────────────────────────
            Column {
                Layout.fillWidth: true
                visible: page.section === "alerts"
                spacing: 14

                StudioCard {
                    title: page.shell.i18n("Alerts")
                    caption: page.shell.alertMsg !== "" ? page.shell.alertMsg : page.shell.i18n("Each one is sent once per limit window, after a refresh, by your system's own notifications.")

                    StudioRow {
                        label: page.shell.i18n("Quota alerts")
                        desc: page.shell.i18n("A notification when a limit passes the amber or the red mark below.")
                        dot: page.shell.alertOptions.enabled ? Theme.ok : Tone.c(Appearance.Palette, Theme.dim)
                        StudioSwitch {
                            objectName: "alertsSwitch"
                            checked: page.shell.alertOptions.enabled
                            onToggled: on => page.shell.setAlertOption("enabled", on)
                        }
                    }
                    StudioRow {
                        visible: page.shell.alertOptions.enabled
                        label: page.shell.i18n("Forecasts")
                        desc: page.shell.i18n("Also when a limit will be reached before it resets, at the current pace.")
                        StudioSwitch {
                            checked: page.shell.alertOptions.forecast
                            onToggled: on => page.shell.setAlertOption("forecast", on)
                        }
                    }
                    StudioRow {
                        visible: page.shell.alertOptions.enabled
                        label: page.shell.i18n("Free again")
                        desc: page.shell.i18n("Also when a limit that was full has reset.")
                        StudioSwitch {
                            checked: page.shell.alertOptions.reset
                            onToggled: on => page.shell.setAlertOption("reset", on)
                        }
                    }
                    StudioRow {
                        visible: page.shell.alertOptions.enabled
                        label: page.shell.i18n("Quiet hours")
                        desc: page.shell.i18n("Nothing is sent in these hours; what still holds is sent afterwards.")
                        Row {
                            spacing: 8
                            StudioSelect {
                                visible: page.shell.alertOptions.quiet
                                width: 84
                                options: page.hours
                                value: page.shell.alertOptions.quietFrom
                                onChosen: v => page.shell.setAlertOption("quietFrom", v)
                            }
                            Text {
                                visible: page.shell.alertOptions.quiet
                                anchors.verticalCenter: parent.verticalCenter
                                text: "–"
                                color: Tone.c(Appearance.Palette, Theme.muted)
                                font.pixelSize: 11
                            }
                            StudioSelect {
                                visible: page.shell.alertOptions.quiet
                                width: 84
                                options: page.hours
                                value: page.shell.alertOptions.quietTo
                                onChosen: v => page.shell.setAlertOption("quietTo", v)
                            }
                            StudioSwitch {
                                anchors.verticalCenter: parent.verticalCenter
                                checked: page.shell.alertOptions.quiet
                                onToggled: on => page.shell.setAlertOption("quiet", on)
                            }
                        }
                    }
                    StudioRow {
                        visible: page.shell.alertOptions.enabled
                        label: page.shell.i18n("Test")
                        StudioButton {
                            text: page.shell.i18n("Send a test alert")
                            onClicked: page.shell.sendTestAlert()
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("Limits")
                    caption: page.shell.i18n("Percent used at which a number turns amber and red, in the popup and on the panel, alerts or not.")

                    StudioRow {
                        label: page.shell.i18n("Amber from")
                        dot: Theme.warn
                        StudioPercent {
                            from: 0.01
                            to: 0.99
                            value: page.shell.alertOptions.warn / 100
                            onChosen: v => page.shell.setAlertOption("warn", Math.round(v * 100))
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Red from")
                        dot: Theme.bad
                        StudioPercent {
                            from: 0.02
                            value: page.shell.alertOptions.critical / 100
                            onChosen: v => page.shell.setAlertOption("critical", Math.round(v * 100))
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("API budget")
                    caption: page.shell.i18n("Counts what metered API keys cost this calendar month: recorded charges, and tokens at list prices. Work a plan covers is left out. The card is on the Usage & Spend tab.")

                    StudioRow {
                        label: page.shell.i18n("Monthly budget")
                        desc: page.shell.budget ? page.shell.i18n("%1 of %2 spent this month.", page.money(page.shell.budget.spentUSD), page.money(page.shell.budget.budgetUSD)) : page.shell.i18n("In US dollars. Empty for none.")
                        dot: "#34d399"
                        Row {
                            spacing: 6
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: "$"
                                color: Tone.c(Appearance.Palette, Theme.muted)
                                font.pixelSize: 11
                            }
                            StudioField {
                                id: budgetField
                                width: 80
                                readonly property real stored: Number((page.shell.settings.budget || {}).monthlyUSD || 0)
                                value: stored > 0 ? String(stored) : ""
                                placeholder: "0"
                                onCommitted: v => {
                                    var n = Number(String(v).replace(",", ".").replace("$", ""));
                                    page.shell.setSetting("budget", "monthlyUSD", isFinite(n) && n > 0 ? Math.round(n * 100) / 100 : 0);
                                }
                            }
                        }
                    }
                    StudioRow {
                        visible: page.shell.budget !== null
                        label: page.shell.i18n("Budget alerts")
                        desc: page.shell.alertOptions.enabled ? page.shell.i18n("At the amber mark, and when the budget is spent.") : page.shell.i18n("Needs quota alerts to be on.")
                        StudioSwitch {
                            enabled: page.shell.alertOptions.enabled
                            checked: page.shell.alertOptions.enabled && (page.shell.settings.budget || {}).alert !== false
                            onToggled: on => page.shell.setSetting("budget", "alert", on)
                        }
                    }
                }
            }

            // ── Data ─────────────────────────────────────────────────────
            Column {
                Layout.fillWidth: true
                visible: page.section === "data"
                spacing: 14

                StudioCard {
                    title: page.shell.i18n("Refresh")

                    StudioRow {
                        label: page.shell.i18n("Refresh")
                        dot: Tone.c(Appearance.Palette, Theme.dim)
                        StudioSelect {
                            width: 130
                            options: page.zip([60, 120, 300, 600, 900, 1800], [page.shell.i18n("1 min"), page.shell.i18n("2 min"), page.shell.i18n("5 min"), page.shell.i18n("10 min"), page.shell.i18n("15 min"), page.shell.i18n("30 min")])
                            value: page.shell.settings.pollSec || 300
                            onChosen: v => page.shell.setSetting2("pollSec", v)
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("Pricing")

                    StudioRow {
                        label: page.shell.i18n("Pricing")
                        desc: page.shell.pricingLoading || page.shell.pricingStatus !== "" || page.shell.pricingError !== "" ? page.pricingMessage() : ""
                        dot: page.shell.pricingLoading ? Theme.warn : page.shell.pricingStatus === "" ? Tone.c(Appearance.Palette, Theme.dim) : page.shell.pricingStatus === "stale-good" ? Theme.warn : page.shell.pricingStatus === "no-cache" ? Theme.bad : Theme.ok
                        StudioButton {
                            text: page.shell.pricingLoading ? page.shell.i18n("Refreshing…") : page.shell.i18n("Refresh pricing")
                            enabled: !page.shell.pricingLoading
                            onClicked: page.shell.refreshPricing()
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("History")
                    caption: page.shell.i18n("The chart's recorded history, as JSON — for a backup, or to carry it to another machine.")

                    StudioRow {
                        label: page.shell.i18n("History")
                        desc: page.shell.historyMsg !== "" ? page.shell.historyMsg : page.shell.i18np("%1 point", "%1 points", page.shell.usageHistory.length)
                        dot: page.shell.activeAccent
                        StudioButton {
                            text: page.shell.i18n("Export")
                            onClicked: page.shell.exportHistory()
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Delete older history")
                        desc: page.shell.i18n("Keep the last N days and delete everything before that.")
                        dot: Theme.warn
                        Row {
                            spacing: 8
                            StudioField {
                                width: 64
                                value: String(page.pruneDays)
                                onCommitted: v => {
                                    var n = parseInt(v, 10);
                                    if (n > 0)
                                        page.pruneDays = n;
                                    else
                                        value = String(page.pruneDays);
                                }
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: page.shell.i18n("days")
                                color: Tone.c(Appearance.Palette, Theme.muted)
                                font.pixelSize: 11
                            }
                            StudioButton {
                                text: page.shell.i18n("Delete older")
                                onClicked: page.shell.pruneHistory(page.pruneDays)
                            }
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Auto-delete")
                        desc: page.shell.i18n("On every start, delete history older than this many days. 0 keeps everything.")
                        dot: Tone.c(Appearance.Palette, Theme.dim)
                        Row {
                            spacing: 8
                            StudioField {
                                width: 64
                                value: String(Number(page.shell.settings.historyKeepDays || 0))
                                onCommitted: v => {
                                    var n = parseInt(v, 10);
                                    if (n >= 0)
                                        page.shell.setSetting2("historyKeepDays", n);
                                    else
                                        value = String(Number(page.shell.settings.historyKeepDays || 0));
                                }
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: page.shell.i18n("days")
                                color: Tone.c(Appearance.Palette, Theme.muted)
                                font.pixelSize: 11
                            }
                        }
                    }
                    StudioRow {
                        label: page.shell.i18n("Delete all history")
                        desc: page.shell.i18n("Removes the whole chart history. Exported copies stay.")
                        dot: Theme.bad
                        StudioButton {
                            text: page.confirmClear ? page.shell.i18n("Click again to delete") : page.shell.i18n("Delete all…")
                            primary: page.confirmClear
                            onClicked: {
                                if (page.confirmClear) {
                                    page.confirmClear = false;
                                    page.shell.clearHistory();
                                } else {
                                    page.confirmClear = true;
                                    confirmTimer.restart();
                                }
                            }
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("Other machines")
                    caption: page.shell.i18n("Each machine writes one file there and reads the others', so the charts have no gaps for what you used elsewhere. Only limits of the same account are joined. tideSI sends nothing itself: the folder has to be one that Syncthing, Nextcloud or the like keeps in step.")

                    StudioRow {
                        label: page.shell.i18n("Shared folder")
                        desc: page.shell.syncError !== "" ? page.shell.syncError : page.shell.i18n("Holds percentages, token totals and this machine's name. Empty keeps the history on this machine.")
                        dot: page.shell.syncError !== "" ? Theme.bad : page.shell.syncFolder !== "" ? Theme.ok : Tone.c(Appearance.Palette, Theme.dim)
                        full: true
                        StudioField {
                            width: parent.width
                            mono: true
                            value: page.shell.syncFolder
                            placeholder: "~/Sync/tidesi"
                            onCommitted: v => page.shell.setSetting("sync", "folder", v)
                        }
                    }
                    Repeater {
                        model: page.shell.machines
                        StudioRow {
                            required property var modelData
                            label: modelData.name + (modelData.self ? " (" + page.shell.i18n("this machine") + ")" : "")
                            desc: page.machineText(modelData)
                            dot: modelData.self ? page.shell.activeAccent : "#94a3b8"
                        }
                    }
                }

                // The confirm lapses on its own, so a stray first click is harmless.
                Timer {
                    id: confirmTimer
                    interval: 4000
                    onTriggered: page.confirmClear = false
                }
            }

            // ── Advanced ─────────────────────────────────────────────────
            Column {
                Layout.fillWidth: true
                visible: page.section === "advanced"
                spacing: 14

                // Registers the app to start at login — the Windows tray app only; a
                // Quickshell config is started by the compositor's own config.
                StudioCard {
                    title: page.shell.i18n("Start at login")
                    visible: page.shell.autostartAvailable === true

                    StudioRow {
                        label: page.shell.i18n("Start at login")
                        desc: page.shell.i18n("Starts tideSI in the tray when you sign in. The same switch is in the tray icon's menu.")
                        StudioSwitch {
                            checked: page.shell.autostart === true
                            onToggled: on => page.shell.setAutostart(on)
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("Backend")
                    visible: page.shell.interpreterControls

                    // Interpreter override, exported as $PYTHON3 to the shell tools. Unlike the
                    // API keys this is a top-level setting, not a keys[] entry, because the
                    // shell scripts need it before any Python runs.
                    StudioRow {
                        label: page.shell.i18n("Python")
                        desc: page.shell.i18n("Interpreter for the backend — e.g. a venv's bin/python. Empty auto-detects from PATH (python3 → python3.x → python). The tray helper picks this up on its next refresh.")
                        full: true
                        StudioField {
                            width: parent.width
                            live: true
                            mono: true
                            value: page.shell.settings.pythonPath || ""
                            placeholder: page.shell.i18n("auto-detect")
                            onCommitted: v => {
                                page.shell.setSetting2("pythonPath", v);
                                // Same debounce as the key fields: don't respawn the
                                // backend on every keystroke.
                                pythonRefreshDebounce.restart();
                            }
                        }
                    }
                }

                // Read-only path to the shared CLI, resolved at runtime like backendCommand
                // so it stays correct wherever this is installed.
                StudioCard {
                    title: page.shell.i18n("Terminal")
                    visible: page.shell.interpreterControls
                    caption: page.shell.cliMessage !== "" ? page.shell.cliMessage : ""

                    StudioRow {
                        label: page.shell.i18n("Terminal")
                        desc: page.shell.i18n("Same data as this popup, as a table in a shell. Link it into ~/.local/bin to run it as tidesi-cli, or pass --compact for one status-bar line.")
                        full: true
                        Column {
                            width: parent.width
                            spacing: 8
                            StudioField {
                                id: cliPathField
                                width: parent.width
                                readOnly: true
                                mono: true
                                value: page.shell.cliPath
                            }
                            Row {
                                spacing: 8
                                // QML has no clipboard API without a C++ helper; selecting the
                                // read-only field and copying it is the portable way.
                                StudioButton {
                                    text: page.shell.i18n("Copy")
                                    onClicked: cliPathField.copyAll()
                                }
                                // Runs it right away, in a terminal window of its own.
                                StudioButton {
                                    visible: page.shell.canOpenCli === true
                                    text: page.shell.i18n("Open in terminal")
                                    onClicked: page.shell.openCli()
                                }
                            }
                        }
                    }
                }

                // Applied to every request the backend makes, except those to this
                // machine (local servers never go through a proxy).
                StudioCard {
                    title: page.shell.i18n("Network")
                    caption: page.shell.i18n("Applies on the next refresh, without restarting anything. Requests to this machine never go through it. An environment proxy (HTTPS_PROXY) takes precedence.")

                    StudioRow {
                        label: page.shell.i18n("Proxy")
                        desc: page.shell.i18n("System uses the environment as it is; Off ignores any proxy.")
                        StudioSelect {
                            options: [["system", page.shell.i18n("System")], ["off", page.shell.i18n("Off")], ["http", "HTTP"]]
                            value: (page.shell.settings.proxy || {}).mode || "system"
                            onChosen: v => {
                                page.shell.setSetting("proxy", "mode", v);
                                page.shell.refresh();
                            }
                        }
                    }
                    StudioRow {
                        visible: ((page.shell.settings.proxy || {}).mode || "system") === "http"
                        label: page.shell.i18n("Host")
                        StudioField {
                            width: 200
                            mono: true
                            value: (page.shell.settings.proxy || {}).host || ""
                            placeholder: "127.0.0.1"
                            onCommitted: v => {
                                page.shell.setSetting("proxy", "host", v);
                                page.shell.refresh();
                            }
                        }
                    }
                    StudioRow {
                        visible: ((page.shell.settings.proxy || {}).mode || "system") === "http"
                        label: page.shell.i18n("Port")
                        StudioField {
                            width: 100
                            mono: true
                            value: String((page.shell.settings.proxy || {}).port || "")
                            placeholder: "8080"
                            onCommitted: v => {
                                page.shell.setSetting("proxy", "port", v);
                                page.shell.refresh();
                            }
                        }
                    }
                }

                StudioCard {
                    title: page.shell.i18n("Files")
                    caption: page.shell.i18n("API keys are stored in this file as plain text. Keep it private, and leave a key blank to use an env var or an existing CLI login instead.")

                    StudioRow {
                        label: page.shell.i18n("Configuration file")
                        full: true
                        StudioField {
                            width: parent.width
                            readOnly: true
                            mono: true
                            value: page.shell.configPath
                        }
                    }
                }

                Timer {
                    id: pythonRefreshDebounce
                    interval: 1200
                    onTriggered: page.shell.refresh()
                }
            }

            // ── Info ─────────────────────────────────────────────────────
            ProjectInfoPane {
                id: infoPane
                Layout.fillWidth: true
                visible: page.section === "info"
                shell: page.shell
            }
        }
    }
}
