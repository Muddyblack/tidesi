import QtQuick
import ".."
import "../theme" as Appearance
import QtQuick.Controls.Basic as Controls
import "Theme.js" as Theme
import "../js/Tone.js" as Tone

// Dropdown over [[value, label], …]; `chosen(value)` fires on a user pick.
Controls.ComboBox {
    id: control

    property var options: []
    property var value
    signal chosen(var value)

    // The pick is announced once the popup has closed. A choice that restyles
    // the whole popup is applied after the combo has finished closing.
    property var pending
    property bool hasPending: false

    model: options
    currentIndex: Math.max(0, options.findIndex(o => String(o[0]) === String(value)))
    displayText: options.length ? (options[currentIndex] ?? options[0])[1] : ""
    implicitWidth: 160
    implicitHeight: 30
    font.pixelSize: 11
    onActivated: index => {
        // The arrow keys pick without opening it.
        if (!control.popup.visible) {
            control.chosen(options[index][0]);
            return;
        }
        control.pending = options[index][0];
        control.hasPending = true;
    }
    Accessible.name: selectName.rowLabel
    KeyFocus {
        id: selectName
        visible: false
    }

    background: Rectangle {
        radius: 8
        color: Tone.c(Appearance.Palette, Theme.sunk)
        border.width: control.visualFocus ? 2 : 1
        border.color: control.visualFocus ? Theme.brandTop : control.hovered || control.popup.visible ? Tone.c(Appearance.Palette, "#40ffffff") : Tone.c(Appearance.Palette, Theme.line2)
    }
    contentItem: Text {
        leftPadding: 10
        rightPadding: 24
        text: control.displayText
        color: Tone.c(Appearance.Palette, Theme.text)
        font: control.font
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Text {
        x: control.width - width - 10
        anchors.verticalCenter: parent.verticalCenter
        text: "▾"
        color: Tone.c(Appearance.Palette, Theme.muted)
        font.pixelSize: 11
    }
    delegate: Controls.ItemDelegate {
        id: item
        required property var modelData
        required property int index
        highlighted: control.highlightedIndex === index
        width: control.width
        height: 28
        contentItem: Text {
            text: item.modelData[1]
            color: item.index === control.currentIndex ? Theme.brandTop : Tone.c(Appearance.Palette, Theme.text)
            font: control.font
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 6
            color: item.hovered || item.highlighted ? Tone.c(Appearance.Palette, "#1affffff") : "transparent"
        }
    }
    popup: Controls.Popup {
        onClosed: Qt.callLater(function () {
            if (!control.hasPending)
                return;
            control.hasPending = false;
            control.chosen(control.pending);
        })
        y: control.height + 4
        width: control.width
        padding: 4
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 300)
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
        }
        background: Rectangle {
            radius: 10
            color: Tone.c(Appearance.Palette, "#15181d")
            border.width: 1
            border.color: Tone.c(Appearance.Palette, Theme.line2)
        }
    }
}
