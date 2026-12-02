// SPDX-License-Identifier: AGPL-3.0-or-later
// A command for the user to run in a terminal (or, with isLink, a web
// address): what it is, the text as selectable monospace, and a copy button.
// Never runs or opens anything: the clipboard is the GUI's only output.
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: row
    required property QtObject backend
    property string label: ""
    property string command: ""
    property bool isLink: false

    Layout.fillWidth: true
    spacing: 0
    visible: command !== ""

    QQC2.Label {
        textFormat: Text.PlainText
        text: row.label
        visible: text !== ""
        wrapMode: Text.Wrap
        Layout.fillWidth: true
        color: applicationWindow().secondaryTextColor
    }
    RowLayout {
        Layout.fillWidth: true
        Kirigami.SelectableLabel {
            text: row.command
            font.family: "monospace"
            wrapMode: Text.WrapAnywhere
            Layout.fillWidth: true
            Accessible.name: (row.isLink ? qsTr("Address: %1") : qsTr("Command: %1")).arg(row.command)
        }
        QQC2.Button {
            icon.name: "edit-copy"
            text: qsTr("Copy")
            display: row.width < Kirigami.Units.gridUnit * 20 ? QQC2.AbstractButton.IconOnly
                                                              : QQC2.AbstractButton.TextBesideIcon
            Accessible.name: row.isLink ? qsTr("Copy address") : row.label ? qsTr("Copy command: %1").arg(row.label) : qsTr("Copy command")
            QQC2.ToolTip.text: Accessible.name
            QQC2.ToolTip.visible: hovered && display === QQC2.AbstractButton.IconOnly
            onClicked: row.backend.copyText(row.command, row.isLink ? qsTr("Address copied to the clipboard.")
                                                                    : qsTr("Command copied to the clipboard."))
        }
    }
}
