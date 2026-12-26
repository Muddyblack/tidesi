import QtQuick
import ".."
import "../theme" as Appearance
import "Theme.js" as Theme
import "../js/Tone.js" as Tone

// Round colour swatches. Any #rrggbb can be typed in a StudioField beside it.
Flow {
    id: control

    property var swatches: []
    property string value: ""
    signal activated(string value)

    spacing: 8

    Repeater {
        model: control.swatches
        Item {
            id: swatch
            required property var modelData
            readonly property bool chosen: String(control.value).toLowerCase() === String(modelData).toLowerCase()
            width: 20
            height: 20
            Rectangle {
                anchors.centerIn: parent
                width: 28
                height: 28
                radius: 14
                visible: swatch.chosen
                color: "transparent"
                border.width: 2
                border.color: Tone.c(Appearance.Palette, Theme.text)
            }
            Rectangle {
                anchors.fill: parent
                radius: 10
                color: swatch.modelData
                border.width: 1
                border.color: Tone.c(Appearance.Palette, "#33ffffff")
            }
            MouseArea {
                id: swatchArea
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: control.activated(swatch.modelData)
            }
            KeyFocus {
                name: swatch.modelData
                role: Accessible.RadioButton
                checkable: true
                checked: swatch.chosen
                radius: 10
                clickArea: swatchArea
            }
        }
    }
}
