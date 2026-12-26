import QtQuick
import "theme" as Appearance
import QtQuick.Layouts
import "js/Pace.js" as Pace
import "js/Tone.js" as Tone

// A labelled usage row, ported from the Plasma PopupRow: title + "· reset" +
// live countdown chip + animated %, an optional line with the burn-rate ETA
// and the comparison with the period before, a 20-segment bar with gradient
// partial fill, and an optional sub-label.
ColumnLayout {
    id: row

    property string label: ""
    property string detail: ""
    property string note: ""
    property string resetText: ""
    property string countdownText: ""
    property real value: 0
    property color barColor: "#7dd3fc"
    property bool showMeter: true
    // Shown in a bubble while the row is hovered (name, used share, reset time).
    property string tooltipText: ""
    // Burn-rate ETA ("~3h to 100%"), "" when the row is not climbing.
    property string etaText: ""
    // Comparison with the period before ("+12% vs last week"), "" when there
    // is nothing to compare with.
    property string deltaText: ""
    // Percent of the window gone by, where the pace marker stands; -1 for none.
    property real paceMarker: -1
    // How that compares ("26 points ahead of an even pace"), "" when even.
    property string paceText: ""
    // How the used percentage reads ("82%", or "18% left").
    property var percentFormat: function (pct) {
        return Math.round(pct) + "%";
    }
    // What a screen reader says for the whole row.
    property string spokenText: label

    // The bar's fill: what is used, or what is left (Settings → Display).
    readonly property real barValue: Pace.shownPct(value, Appearance.Palette.showLeft)
    Accessible.role: Accessible.StaticText
    Accessible.name: row.spokenText

    readonly property color dangerColor: Tone.isLight(Appearance.Palette) ? "#c62828" : "#ff4d4d"
    readonly property color warningColor: Tone.isLight(Appearance.Palette) ? "#c2410c" : "#ffa64d"
    readonly property int segmentCount: 20

    Layout.fillWidth: true
    spacing: 5

    property real displayValue: 0
    onValueChanged: displayValue = value
    Component.onCompleted: displayValue = value
    Behavior on displayValue {
        NumberAnimation {
            duration: 600
            easing.type: Easing.OutCubic
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 6

        Text {
            text: row.label
            font.bold: true
            font.pixelSize: 13
            color: Tone.c(Appearance.Palette, "#f8fafc")
        }

        Text {
            visible: row.resetText !== ""
            text: "· " + row.resetText
            font.pixelSize: 11
            opacity: 0.5
            color: Tone.c(Appearance.Palette, "#f8fafc")
        }

        Item {
            Layout.fillWidth: true
        }

        Rectangle {
            visible: row.countdownText !== ""
            Layout.preferredHeight: 20
            Layout.preferredWidth: cdLabel.implicitWidth + 14
            radius: 4
            color: Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.06))
            border.width: 1
            border.color: Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.12))
            Layout.alignment: Qt.AlignVCenter

            Text {
                id: cdLabel
                anchors.centerIn: parent
                text: row.countdownText
                font.pixelSize: 11
                color: Tone.c(Appearance.Palette, "#f8fafc")
                opacity: 0.8
            }
        }

        Item {
            Layout.preferredWidth: 2
        }

        Text {
            visible: row.showMeter
            text: row.percentFormat(row.displayValue)
            font.bold: true
            font.pixelSize: 14
            color: row.value >= Appearance.Palette.criticalPct ? row.dangerColor : row.value >= Appearance.Palette.warnPct ? row.warningColor : Tone.ink(Appearance.Palette, row.barColor)
            Layout.alignment: Qt.AlignVCenter
        }
    }

    RowLayout {
        visible: row.showMeter && (row.etaText !== "" || row.paceText !== "" || row.deltaText !== "")
        Layout.fillWidth: true
        spacing: 6

        Text {
            visible: row.etaText !== ""
            text: "↗ " + row.etaText
            font.pixelSize: 10
            color: row.warningColor
            opacity: 0.9
        }

        // One of the two: a row that is about to fill up needs no more said.
        Text {
            visible: row.etaText === "" && row.paceText !== ""
            text: row.paceText
            font.pixelSize: 10
            color: Tone.c(Appearance.Palette, "#94a3b8")
        }

        Item {
            Layout.fillWidth: true
        }

        Text {
            visible: row.deltaText !== ""
            text: row.deltaText
            font.pixelSize: 10
            color: Tone.c(Appearance.Palette, "#94a3b8")
        }
    }

    Item {
        visible: row.showMeter
        Layout.fillWidth: true
        Layout.preferredHeight: visible ? 8 : 0

        Row {
            anchors.fill: parent
            spacing: 3

            Repeater {
                model: row.segmentCount

                Rectangle {
                    width: (row.width - (row.segmentCount - 1) * 3) / row.segmentCount
                    height: parent.height
                    radius: 2
                    readonly property real segThresh: (index + 1) * (100 / row.segmentCount)
                    readonly property real prevThresh: index * (100 / row.segmentCount)
                    readonly property real fillRatio: {
                        if (row.barValue >= segThresh)
                            return 1.0;
                        if (row.barValue <= prevThresh)
                            return 0.0;
                        return (row.barValue - prevThresh) / (100 / row.segmentCount);
                    }
                    color: Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.06))
                    border.width: 1
                    border.color: Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.10))

                    Rectangle {
                        anchors {
                            left: parent.left
                            top: parent.top
                            bottom: parent.bottom
                            margins: 1
                        }
                        width: Math.max(0, (parent.width - 2) * parent.fillRatio)
                        radius: 1.5
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop {
                                position: 0.0
                                color: Qt.lighter(row.barColor, 1.15)
                            }
                            GradientStop {
                                position: 1.0
                                color: row.barColor
                            }
                        }
                        Behavior on width {
                            NumberAnimation {
                                duration: 500
                                easing.type: Easing.OutCubic
                            }
                        }
                    }
                }
            }
        }

        // Where the bar would end on an even pace.
        PaceTick {
            objectName: "paceTick"
            position: row.paceMarker < 0 ? -1 : Pace.shownPct(row.paceMarker, Appearance.Palette.showLeft) / 100
        }
    }

    Text {
        visible: row.detail !== ""
        Layout.fillWidth: true
        text: row.detail
        color: Tone.c(Appearance.Palette, "#94a3b8")
        font.pixelSize: 11
        wrapMode: Text.WordWrap
    }

    Text {
        visible: row.note !== ""
        Layout.fillWidth: true
        text: row.note
        color: Tone.c(Appearance.Palette, "#94a3b8")
        font.pixelSize: 10
        wrapMode: Text.WordWrap
    }

    // Hover bubble. A zero-height layout item whose mouse area reaches back up
    // over the whole row, so the row keeps its layout. Not a HoverHandler on
    // the row itself: on a ColumnLayout that a Repeater creates, it crashes
    // Qt 6.12 (QQuickItemPrivate::handlePointerEvent from addChild).
    Item {
        Layout.fillWidth: true
        Layout.preferredHeight: 0

        MouseArea {
            id: rowHover
            x: 0
            y: -row.height
            width: row.width
            height: row.height
            hoverEnabled: row.tooltipText !== ""
            acceptedButtons: Qt.NoButton

            TipBubble {
                visible: rowHover.containsMouse && row.tooltipText !== ""
                delay: 450
                text: row.tooltipText
                x: rowHover.mouseX + 10
                y: rowHover.mouseY + 20
            }
        }
    }
}
