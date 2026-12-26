import QtQuick
import "theme" as Appearance
import "js/Tone.js" as Tone

// The mark on a usage bar where an even pace would stand now. `position` is a
// fraction of the bar's width, negative for none. Declared inside the bar.
Rectangle {
    property real position: -1

    visible: position >= 0
    width: 2
    height: parent ? parent.height + 6 : 0
    y: -3
    x: parent ? Math.round(Math.max(0, Math.min(1, position)) * (parent.width - width)) : 0
    radius: 1
    color: Tone.c(Appearance.Palette, "#f8fafc")
    opacity: 0.85
}
