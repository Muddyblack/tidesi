import QtQuick
import "theme" as Appearance
import QtQuick.Layouts
import "js/FeatureTabs.js" as FeatureTabs
import "js/OpenCodeUsage.js" as UsageFormat
import "js/Tone.js" as Tone
import "js/Usage.js" as Usage

// Usage & Spend → Projects: what each folder's sessions came to. Only the
// folder's own name ever reaches the frontend, never its path. A row opens the
// Sessions tab, searched for that name.
ColumnLayout {
    id: page

    property var shell
    property int windowDays: 0
    // How many rows show before "Show all".
    readonly property int shortCount: 12
    property bool showAll: false

    readonly property var rows: page.visible ? Usage.projectRows(shell.localSpend, page.windowDays, shell.todayTick) : []
    readonly property real dearest: {
        var most = 0;
        for (var i = 0; i < rows.length; i++)
            most = Math.max(most, rows[i].cost);
        return most;
    }
    readonly property bool canSearch: shell.settings.sessionsEnabled !== false

    function note(row) {
        var parts = [shell.i18n("Mostly %1", FeatureTabs.localSourceLabel(row.source)), shell.i18np("%1 session", "%1 sessions", row.sessions)];
        if (row.tokens > 0)
            parts.push(shell.i18n("%1 tokens", UsageFormat.compactTokens(row.tokens)));
        // All of it or part of it: only the rest was paid for.
        if (row.planUSD > 0)
            parts.push(row.usd > 0 ? shell.i18n("%1 covered by a plan", FeatureTabs.formatMoney(row.planUSD)) : shell.i18n("covered by a plan"));
        return parts.join(" · ");
    }

    spacing: 8

    Text {
        Layout.fillWidth: true
        text: page.rows.length > 0 ? shell.i18n("By the folder each session ran in, at API prices. A session counts on the day it was last active.") : shell.i18n("No local sessions in this timeframe.")
        wrapMode: Text.WordWrap
        font.pixelSize: 10
        opacity: 0.5
        color: Tone.c(Appearance.Palette, "#f8fafc")
    }

    Repeater {
        model: page.showAll ? page.rows : page.rows.slice(0, page.shortCount)

        Rectangle {
            id: row
            required property var modelData
            readonly property bool named: modelData.name !== ""
            readonly property bool usable: named && page.canSearch
            readonly property string amount: modelData.cost > 0 ? (modelData.partial ? "≥ " : "") + FeatureTabs.formatMoney(modelData.cost) : "—"
            readonly property string title: named ? modelData.name : page.shell.i18n("No folder known")

            Layout.fillWidth: true
            implicitHeight: body.implicitHeight + 16
            radius: 8
            color: rowMouse.containsMouse && usable ? Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.08)) : Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.04))
            border.width: 1
            border.color: Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.08))

            MouseArea {
                id: rowMouse
                anchors.fill: parent
                enabled: row.usable
                hoverEnabled: true
                cursorShape: row.usable ? Qt.PointingHandCursor : Qt.ArrowCursor
                onClicked: page.shell.searchSessions(row.modelData.name)
            }
            KeyFocus {
                name: row.title + ", " + row.amount + ", " + page.note(row.modelData)
                description: row.usable ? page.shell.i18n("Show its sessions") : ""
                enabled: row.usable
                clickArea: rowMouse
                radius: 8
            }

            ColumnLayout {
                id: body
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 8
                spacing: 4

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Text {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: row.title
                        textFormat: Text.PlainText
                        font.bold: row.named
                        font.italic: !row.named
                        font.pixelSize: 12
                        elide: Text.ElideMiddle
                        color: Tone.c(Appearance.Palette, "#f8fafc")
                    }
                    Text {
                        text: row.amount
                        font.bold: true
                        font.family: "monospace"
                        font.pixelSize: 12
                        color: Tone.c(Appearance.Palette, "#f8fafc")
                    }
                }
                // Beside the dearest one.
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 3
                    visible: page.dearest > 0
                    radius: 1.5
                    color: Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.06))
                    Rectangle {
                        width: page.dearest > 0 ? parent.width * row.modelData.cost / page.dearest : 0
                        height: parent.height
                        radius: parent.radius
                        color: "#34d399"
                    }
                }
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: page.note(row.modelData)
                    font.pixelSize: 10
                    opacity: 0.45
                    elide: Text.ElideRight
                    color: Tone.c(Appearance.Palette, "#f8fafc")
                }
            }
        }
    }

    SettingsButton {
        visible: page.rows.length > page.shortCount
        Layout.alignment: Qt.AlignHCenter
        text: page.showAll ? page.shell.i18n("Show fewer") : page.shell.i18n("Show all %1", page.rows.length)
        onClicked: page.showAll = !page.showAll
    }
}
