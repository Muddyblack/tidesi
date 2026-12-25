import QtQuick
import "theme" as Appearance
import "js/Tone.js" as Tone

// Makes something that is drawn by hand and clicked through a MouseArea work
// without a mouse: it is reached with Tab, pressed with Enter or Space, shows a
// ring while it has the focus, and tells a screen reader what it is. Declared
// inside the control it stands for, which it fills:
//
//     KeyFocus {
//         name: shell.i18n("Refresh")
//         clickArea: refreshMouse       // pressing it clicks this MouseArea…
//         onActivated: doSomething()    // …or say what it does here
//     }
//
// Clicking never moves the focus here, so the ring is only seen by someone
// using the keyboard.
Item {
    id: control

    // What a screen reader says: the control's name, and what else is worth
    // hearing about it.
    property string name: ""
    property string description: ""
    property int role: Accessible.Button
    property bool checkable: false
    property bool checked: false
    // The one of its group that is on (a tab, a segment).
    property bool selected: false
    property var clickArea: null
    property real radius: 6

    signal activated
    // An arrow key: -1 for left or down, 1 for right or up. Only `adjustable`
    // controls (a slider, a list grip) take the arrows.
    property bool adjustable: false
    signal stepped(int direction)

    // Settings rows carry the name of the control in them.
    readonly property string rowLabel: {
        for (var item = control.parent; item; item = item.parent)
            if (item.studioRowLabel !== undefined)
                return item.studioRowLabel;
        return "";
    }

    function press() {
        if (!control.enabled)
            return;
        if (control.clickArea)
            control.clickArea.clicked(null);
        control.activated();
    }

    function step(event, direction) {
        event.accepted = control.adjustable;
        if (control.adjustable)
            control.stepped(direction);
    }

    // Tabbing to something below the fold scrolls it into view.
    function reveal() {
        for (var item = control.parent; item; item = item.parent) {
            if (item.contentY === undefined || item.contentItem === undefined || item.contentHeight <= item.height)
                continue;
            var top = control.mapToItem(item.contentItem, 0, 0).y;
            var margin = 12;
            var target = item.contentY;
            if (top + control.height + margin > item.contentY + item.height)
                target = top + control.height + margin - item.height;
            if (top - margin < target)
                target = top - margin;
            item.contentY = Math.max(0, Math.min(item.contentHeight - item.height, target));
        }
    }

    anchors.fill: parent
    activeFocusOnTab: true
    onActiveFocusChanged: if (activeFocus)
        control.reveal()

    Accessible.role: control.role
    Accessible.name: control.name !== "" ? control.name : control.rowLabel
    Accessible.description: control.description
    Accessible.focusable: true
    Accessible.checkable: control.checkable
    Accessible.checked: control.checked
    Accessible.selected: control.selected
    Accessible.onPressAction: control.press()
    Accessible.onToggleAction: control.press()

    Keys.onReturnPressed: control.press()
    Keys.onEnterPressed: control.press()
    Keys.onSpacePressed: control.press()
    Keys.onLeftPressed: event => control.step(event, -1)
    Keys.onDownPressed: event => control.step(event, -1)
    Keys.onRightPressed: event => control.step(event, 1)
    Keys.onUpPressed: event => control.step(event, 1)

    Rectangle {
        anchors.fill: parent
        anchors.margins: -2
        visible: control.activeFocus
        radius: control.radius + 2
        color: "transparent"
        border.width: 2
        border.color: Tone.isLight(Appearance.Palette) ? "#2879b9" : "#7cc0f5"
    }
}
