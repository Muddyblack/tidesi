import QtQuick
import "theme" as Appearance
import QtQuick.Controls.Basic as QC
import "js/Tone.js" as Tone

QC.Button {
    id: btn
    implicitHeight: 26
    padding: 8

    contentItem: Text {
        text: btn.text
        font.pixelSize: 10
        color: Tone.c(Appearance.Palette, "#f8fafc")
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
    // Space is the button's own; everything else here takes Enter as well.
    Keys.onReturnPressed: btn.click()
    Keys.onEnterPressed: btn.click()

    background: Rectangle {
        radius: 5
        color: btn.hovered ? Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.12)) : Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.06))
        border.width: btn.visualFocus ? 2 : 1
        border.color: btn.visualFocus ? "#7cc0f5" : Tone.c(Appearance.Palette, Qt.rgba(1, 1, 1, 0.14))
        Behavior on color {
            ColorAnimation {
                duration: 120
            }
        }
    }
}
