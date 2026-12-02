// SPDX-License-Identifier: AGPL-3.0-or-later
// Progressive disclosure: a heading button that shows or hides technical
// detail (paths, commands, raw values). Collapsed by default so primary
// views stay readable; reachable and toggled with Tab + Space/Enter.
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: root
    property string title: ""
    property bool expanded: false
    default property alias content: body.data

    Layout.fillWidth: true
    spacing: Kirigami.Units.smallSpacing

    QQC2.ToolButton {
        id: toggle
        text: root.title
        icon.name: root.expanded ? "arrow-down" : (toggle.mirrored ? "arrow-left" : "arrow-right")
        // Not checkable: a checked tool button looks pressed in.
        onClicked: root.expanded = !root.expanded
        // The desktop style paints text and icon itself; no custom
        // contentItem (it would be drawn twice).
        display: QQC2.AbstractButton.TextBesideIcon
        font.weight: Font.DemiBold
        Layout.alignment: Qt.AlignLeft
        Accessible.name: root.title
        Accessible.description: root.expanded ? qsTr("Expanded; press Space to hide") : qsTr("Collapsed; press Space to show")
    }

    ColumnLayout {
        id: body
        visible: root.expanded
        Layout.fillWidth: true
        Layout.leftMargin: Kirigami.Units.largeSpacing
        spacing: Kirigami.Units.largeSpacing
    }
}
