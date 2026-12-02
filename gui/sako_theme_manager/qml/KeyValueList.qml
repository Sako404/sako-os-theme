// SPDX-License-Identifier: AGPL-3.0-or-later
// Label/value rows for data that changes at runtime. Kirigami.FormLayout
// cannot hold a Repeater whose items are rebuilt (on every refresh it logged
// "Cannot read property 'Accessible' of null"), so dynamic rows use this
// grid; it mimics FormLayout: optional section title, right-aligned labels,
// centred block.
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: list
    // [{label, value, mono?: bool, chip?: string, chipHint?: string}]
    property var rows: []
    property string title: ""
    property int valueWidth: Kirigami.Units.gridUnit * 22
    // Long labels (config keys): label above value, both wrapping to the
    // available width, so nothing is cut off in a narrow column.
    property bool stacked: false

    Layout.alignment: stacked ? Qt.AlignLeft : Qt.AlignHCenter
    Layout.fillWidth: stacked
    Layout.maximumWidth: parent ? parent.width : implicitWidth
    spacing: Kirigami.Units.smallSpacing
    visible: rows.length > 0

    Kirigami.Heading {
        visible: list.title !== ""
        text: list.title
        level: 3
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: Kirigami.Units.largeSpacing
    }
    Kirigami.Separator {
        visible: list.title !== ""
        Layout.alignment: Qt.AlignHCenter
        Layout.fillWidth: list.stacked
        Layout.preferredWidth: Math.max(grid.implicitWidth, Kirigami.Units.gridUnit * 12)
    }

    Repeater {
        model: list.stacked ? list.rows : []
        delegate: ColumnLayout {
            required property var modelData
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.smallSpacing
            spacing: 0
            QQC2.Label {
                textFormat: Text.PlainText
                text: modelData.label
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                Layout.fillWidth: true
                color: applicationWindow().secondaryTextColor
            }
            QQC2.Label {
                textFormat: Text.PlainText
                text: modelData.value
                font.family: modelData.mono ? "monospace" : Kirigami.Theme.defaultFont.family
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                Layout.fillWidth: true
                Accessible.name: modelData.label + ": " + modelData.value
            }
        }
    }

    GridLayout {
        id: grid
        visible: !list.stacked
        columns: 3
        columnSpacing: Kirigami.Units.smallSpacing
        rowSpacing: Kirigami.Units.smallSpacing
        Layout.alignment: Qt.AlignHCenter

        Repeater {
            model: list.rows
            delegate: QQC2.Label {
                required property var modelData
                textFormat: Text.PlainText
                text: modelData.label + ":"
                Layout.row: index
                Layout.column: 0
                Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                required property int index
            }
        }
        Repeater {
            model: list.rows
            delegate: QQC2.Label {
                required property var modelData
                required property int index
                Layout.row: index
                Layout.column: 1
                Layout.maximumWidth: list.valueWidth
                Layout.alignment: Qt.AlignLeft | Qt.AlignVCenter
                textFormat: Text.PlainText
                text: modelData.value
                font.family: modelData.mono ? "monospace" : Kirigami.Theme.defaultFont.family
                wrapMode: Text.WrapAnywhere
                Accessible.name: modelData.label + ": " + modelData.value
            }
        }
        Repeater {
            model: list.rows
            delegate: Kirigami.Chip {
                required property var modelData
                required property int index
                Layout.row: index
                Layout.column: 2
                Layout.alignment: Qt.AlignLeft | Qt.AlignVCenter
                // Keeps the row height when there is no chip.
                opacity: modelData.chip ? 1 : 0
                Accessible.ignored: !modelData.chip
                text: modelData.chip || ""
                closable: false
                checkable: false
                Accessible.name: modelData.chipHint || text
            }
        }
    }
}
