pragma Singleton
import QtQuick

// Shared application colours, independent of Qt's inherited item palettes.
// Updating an inherited palette under a live layout can crash Qt 6.11 in
// QQuickPaletteProvider::updateChildrenPalettes. Ordinary property bindings
// also reach detached menus and tooltips without palette propagation.
QtObject {
    property color window: "#10141c"
    // How every readout shows a percentage (AppState sets them from the
    // settings): the amber and red limits, and whether it counts what is left
    // instead of what is used. Colours always go by what is used.
    property int warnPct: 70
    property int criticalPct: 90
    property bool showLeft: false
}
