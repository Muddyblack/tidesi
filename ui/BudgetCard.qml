import QtQuick
import "theme" as Appearance
import QtQuick.Layouts
import "js/FeatureTabs.js" as FeatureTabs
import "js/Tone.js" as Tone

// This month's metered spend against the budget set in Settings → Alerts, on
// top of Usage & Spend. The tick on the bar is today: spending ahead of it is
// spending faster than the budget lasts.
Rectangle {
    id: card

    property var shell
    // AppState.budget (js/Usage.js budgetState), null without a budget.
    readonly property var budget: shell.budget || null
    readonly property color spentColor: !budget ? "#34d399" : budget.pct >= 100 ? shell.dangerColor : budget.projectedUSD !== null && budget.projectedUSD > budget.budgetUSD ? (Tone.isLight(Appearance.Palette) ? "#c2410c" : "#ffa64d") : "#34d399"

    readonly property string outlook: {
        if (!budget)
            return "";
        if (budget.pct >= 100)
            return shell.i18n("%1 over the budget", FeatureTabs.formatMoney(budget.spentUSD - budget.budgetUSD));
        if (budget.projectedUSD === null)
            return shell.i18n("%1 left", FeatureTabs.formatMoney(budget.budgetUSD - budget.spentUSD));
        var course = FeatureTabs.formatMoney(budget.projectedUSD);
        return budget.projectedUSD > budget.budgetUSD ? shell.i18n("On course for %1, which is %2 over", course, FeatureTabs.formatMoney(budget.projectedUSD - budget.budgetUSD)) : shell.i18n("On course for %1", course);
    }
    readonly property string spentText: budget ? shell.i18n("%1 of %2", FeatureTabs.formatMoney(budget.spentUSD), FeatureTabs.formatMoney(budget.budgetUSD)) : ""
    readonly property string dayText: budget ? shell.i18n("Day %1 of %2", budget.day, budget.days) : ""

    visible: budget !== null
    implicitHeight: body.implicitHeight + 20
    radius: 8
    color: Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.04))
    border.width: 1
    border.color: Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.08))

    Accessible.role: Accessible.Grouping
    Accessible.name: shell.i18n("API budget") + ", " + spentText + ", " + dayText + ", " + outlook

    ColumnLayout {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 10
        spacing: 7

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: card.shell.i18n("API budget this month")
                font.bold: true
                font.pixelSize: 12
                color: Tone.c(Appearance.Palette, "#f8fafc")
            }
            Item {
                Layout.fillWidth: true
            }
            Text {
                text: card.spentText
                font.bold: true
                font.pixelSize: 12
                color: Tone.c(Appearance.Palette, "#f8fafc")
            }
        }

        Rectangle {
            id: track
            Layout.fillWidth: true
            Layout.preferredHeight: 6
            radius: 3
            color: Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.08))
            Rectangle {
                width: card.budget ? parent.width * Math.max(0, Math.min(1, card.budget.pct / 100)) : 0
                height: parent.height
                radius: parent.radius
                color: card.spentColor
            }
            PaceTick {
                position: card.budget ? card.budget.elapsed : -1
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: card.dayText
                font.pixelSize: 10
                opacity: 0.55
                color: Tone.c(Appearance.Palette, "#f8fafc")
            }
            Item {
                Layout.fillWidth: true
            }
            Text {
                text: card.outlook
                font.pixelSize: 10
                color: card.budget && card.spentColor != "#34d399" ? card.spentColor : Tone.c(Appearance.Palette, "#94a3b8")
            }
        }

        Text {
            visible: card.budget !== null && card.budget.estimatedUSD > 0
            Layout.fillWidth: true
            text: card.budget ? card.shell.i18n("Metered keys only; what a plan covers is not counted. %1 of it is estimated from tokens at list prices.", FeatureTabs.formatMoney(card.budget.estimatedUSD)) : ""
            wrapMode: Text.WordWrap
            font.pixelSize: 10
            opacity: 0.45
            color: Tone.c(Appearance.Palette, "#f8fafc")
        }
    }
}
