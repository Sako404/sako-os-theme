// SPDX-License-Identifier: AGPL-3.0-or-later
// One status line: icon, title, state in words (+ state emblem) and one
// action. The whole row is a button; the state is in the accessible name.
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

QQC2.ItemDelegate {
    id: row
    property string iconName: ""
    property string title: ""
    property string subtitle: ""
    property string stateIcon: ""
    property string buttonText: ""
    signal activated()

    Layout.fillWidth: true
    onClicked: activated()
    Accessible.name: title + ": " + subtitle
    Accessible.description: buttonText

    contentItem: RowLayout {
        spacing: Kirigami.Units.largeSpacing
        Kirigami.Icon {
            source: row.iconName
            implicitWidth: Kirigami.Units.iconSizes.medium
            implicitHeight: implicitWidth
            Accessible.ignored: true
        }
        ColumnLayout {
            spacing: 0
            Layout.fillWidth: true
            QQC2.Label {
                textFormat: Text.PlainText
                text: row.title
                font.weight: Font.DemiBold
                Layout.fillWidth: true
                elide: Text.ElideRight
            }
            RowLayout {
                spacing: Kirigami.Units.smallSpacing
                Layout.fillWidth: true
                Kirigami.Icon {
                    source: row.stateIcon
                    visible: row.stateIcon !== ""
                    implicitWidth: Kirigami.Units.iconSizes.small
                    implicitHeight: implicitWidth
                    Accessible.ignored: true
                }
                QQC2.Label {
                    textFormat: Text.PlainText
                    text: row.subtitle
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    color: applicationWindow().secondaryTextColor
                }
            }
        }
        QQC2.Button {
            text: row.buttonText
            visible: row.buttonText !== ""
            // The row itself is the focusable control; the button is the
            // visible affordance for the mouse.
            focusPolicy: Qt.NoFocus
            Accessible.ignored: true
            onClicked: row.activated()
        }
    }
}
