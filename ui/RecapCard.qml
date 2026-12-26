import QtQuick
import "theme" as Appearance
import QtQuick.Layouts
import "js/FeatureTabs.js" as FeatureTabs
import "js/OpenCodeUsage.js" as UsageFormat
import "js/Tone.js" as Tone

// The week that just ended, on top of the Overview tab until it is dismissed.
// It can be saved as a picture; the project's name is left out of that, since
// the picture is for showing around.
Rectangle {
    id: card

    property var shell
    // AppState.weekRecap (js/Usage.js weekRecap), null when there is none.
    readonly property var recap: shell.weekRecap || null
    readonly property bool exporting: shell.exporting === true
    readonly property real tallest: {
        var most = 0;
        var days = recap ? recap.days : [];
        for (var i = 0; i < days.length; i++)
            most = Math.max(most, days[i].tokens);
        return most;
    }

    // "2026-01-31" as a local date; Date() would read it as UTC midnight.
    function dayDate(text) {
        var parts = String(text).split("-");
        return new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]), 12);
    }

    readonly property string changeText: {
        if (!recap || recap.previousTokens <= 0 || recap.tokens <= 0)
            return "";
        var change = Math.round(100 * (recap.tokens - recap.previousTokens) / recap.previousTokens);
        // xgettext:no-javascript-format — "%1%" is a Qt placeholder and a percent sign, not printf
        return shell.i18n("%1% vs the week before", (change > 0 ? "+" : "") + change);
    }
    readonly property var facts: {
        if (!recap)
            return [];
        var out = [
            {
                value: UsageFormat.compactTokens(recap.tokens),
                label: shell.i18n("tokens")
            },
            {
                value: String(recap.sessions),
                label: shell.i18n("sessions")
            }
        ];
        if (recap.limitMs >= 60000)
            out.push({
                value: shell.durationText(recap.limitMs),
                label: shell.i18n("at a limit")
            });
        return out;
    }
    readonly property string mostly: {
        if (!recap)
            return "";
        var tool = FeatureTabs.localSourceLabel(recap.source);
        return recap.project !== "" && !exporting ? shell.i18n("Mostly %1, in %2", tool, recap.project) : shell.i18n("Mostly %1", tool);
    }

    visible: recap !== null
    implicitHeight: body.implicitHeight + 20
    radius: 8
    // Opaque in the picture: there is nothing behind it there.
    color: exporting ? Tone.c(Appearance.Palette, "#0d0f14") : Qt.rgba(0.22, 0.74, 0.97, 0.08)
    border.width: 1
    border.color: Qt.rgba(0.22, 0.74, 0.97, 0.28)

    Accessible.role: Accessible.Grouping
    Accessible.name: shell.i18n("Your week") + ", " + facts.map(function (fact) {
        return fact.value + " " + fact.label;
    }).join(", ") + ", " + mostly

    ColumnLayout {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 10
        spacing: 9

        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Text {
                text: card.shell.i18n("Your week")
                font.bold: true
                font.pixelSize: 12
                color: Tone.c(Appearance.Palette, "#f8fafc")
            }
            Text {
                Layout.fillWidth: true
                text: card.recap ? card.shell.formatDay(card.recap.from) + " – " + card.shell.formatDay(card.dayDate(card.recap.days[6].date).getTime()) : ""
                font.pixelSize: 11
                opacity: 0.5
                color: Tone.c(Appearance.Palette, "#f8fafc")
                elide: Text.ElideRight
            }
            Repeater {
                model: card.exporting ? [] : [
                    {
                        text: card.shell.i18n("Save as picture"),
                        run: function () {
                            card.shell.exportSnapshot(card, "png");
                        }
                    },
                    {
                        text: card.shell.i18n("Dismiss"),
                        run: function () {
                            card.shell.dismissRecap();
                        }
                    }
                ]
                SettingsButton {
                    required property var modelData
                    implicitHeight: 22
                    padding: 6
                    text: modelData.text
                    onClicked: modelData.run()
                }
            }
        }

        // Tokens per day.
        Row {
            id: bars
            Layout.fillWidth: true
            Layout.preferredHeight: 52
            spacing: 6
            Repeater {
                model: card.recap ? card.recap.days : []
                Item {
                    id: dayColumn
                    required property var modelData
                    width: (bars.width - 6 * bars.spacing) / 7
                    height: bars.height
                    Rectangle {
                        width: parent.width
                        height: card.tallest > 0 ? Math.max(2, 36 * dayColumn.modelData.tokens / card.tallest) : 2
                        y: 36 - height
                        radius: 2
                        color: "#38bdf8"
                        opacity: dayColumn.modelData.tokens > 0 ? 0.85 : 0.25
                    }
                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 40
                        text: card.dayDate(dayColumn.modelData.date).toLocaleDateString(card.shell.dateLocale, "ddd")
                        font.pixelSize: 9
                        opacity: 0.5
                        color: Tone.c(Appearance.Palette, "#f8fafc")
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 18
            Repeater {
                model: card.facts
                Column {
                    required property var modelData
                    Text {
                        text: modelData.value
                        font.bold: true
                        font.pixelSize: 14
                        color: Tone.c(Appearance.Palette, "#f8fafc")
                    }
                    Text {
                        text: modelData.label
                        font.pixelSize: 10
                        opacity: 0.55
                        color: Tone.c(Appearance.Palette, "#f8fafc")
                    }
                }
            }
            Item {
                Layout.fillWidth: true
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: card.mostly
                textFormat: Text.PlainText
                font.pixelSize: 10
                opacity: 0.55
                elide: Text.ElideRight
                color: Tone.c(Appearance.Palette, "#f8fafc")
            }
            Text {
                visible: card.changeText !== ""
                text: card.changeText
                font.pixelSize: 10
                color: Tone.c(Appearance.Palette, "#94a3b8")
            }
        }
    }
}
