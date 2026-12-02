// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ScrollablePage {
    id: page
    required property QtObject backend
    title: qsTr("Backups")

    readonly property var txs: (backend.backups || []).slice().reverse()
    readonly property var termBackups: (backend.terminal || {}).backups || []

    function when(tx) {
        // 20261114-214658 -> 2026-11-14 21:46:58
        var m = /^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})/.exec(tx.id)
        return m ? m[1] + "-" + m[2] + "-" + m[3] + " " + m[4] + ":" + m[5] + ":" + m[6] : tx.id
    }
    function openRestore(tx) {
        backend.previewRestore(tx)
        applicationWindow().pushAfter(page, "RestorePage.qml")
    }
    function statusText(s) {
        return ({ "applied": qsTr("Applied"), "restored": qsTr("Restored"),
                  "partially-restored": qsTr("Partly restored"), "failed-restored": qsTr("Failed, restored"),
                  "restore-incomplete": qsTr("Restore incomplete"),
                  "failed-restore-incomplete": qsTr("Failed, restore incomplete") })[s]
               || qsTr("Interrupted (%1)").arg(s)
    }

    actions: [
        Kirigami.Action {
            text: qsTr("Refresh")
            icon.name: "view-refresh"
            onTriggered: page.backend.refresh()
        }
    ]


    ColumnLayout {
        spacing: 0

        QQC2.Label {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            Layout.margins: Kirigami.Units.largeSpacing
            wrapMode: Text.Wrap
            text: qsTr("Every desktop change has its own backup. Restoring one puts back the values saved before it; settings you changed afterwards are kept. Desktop and terminal backups are separate and are restored separately.")
        }

        Kirigami.ListSectionHeader { Layout.fillWidth: true; text: qsTr("Desktop Theme") }

        Kirigami.PlaceholderMessage {
            Layout.fillWidth: true
            visible: page.txs.length === 0
            text: qsTr("No backups yet")
            explanation: qsTr("A backup is created automatically before the first change.")
        }

        Repeater {
            model: page.txs
            delegate: QQC2.ItemDelegate {
                id: row
                required property var modelData
                readonly property bool undoable: ["applied", "partially-restored", "restore-incomplete"].indexOf(modelData.status) >= 0
                Layout.fillWidth: true
                Accessible.name: page.when(modelData) + ", " + modelData.components.join(", ") + ", " + page.statusText(modelData.status)
                onClicked: if (undoable && !page.backend.busy) review.clicked()
                contentItem: RowLayout {
                    spacing: Kirigami.Units.largeSpacing
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        QQC2.Label { textFormat: Text.PlainText; text: page.when(row.modelData); font.weight: Font.DemiBold }
                        QQC2.Label {
                            textFormat: Text.PlainText
                            text: row.modelData.components.join(", ") + " · " + row.modelData.id
                            color: applicationWindow().secondaryTextColor
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                    Kirigami.Chip {
                        text: page.statusText(row.modelData.status)
                        closable: false; checkable: false
                        // A label, not a control: not a Tab stop (found in the VM).
                        activeFocusOnTab: false
                    }
                    QQC2.Button {
                        id: review
                        text: qsTr("Review restore…")
                        icon.name: "document-revert"
                        visible: row.undoable
                        enabled: !page.backend.busy
                        display: page.width < Kirigami.Units.gridUnit * 24 ? QQC2.AbstractButton.IconOnly
                                                                            : QQC2.AbstractButton.TextBesideIcon
                        Accessible.name: qsTr("Review restore of %1").arg(row.modelData.id)
                        QQC2.ToolTip.text: Accessible.name
                        QQC2.ToolTip.visible: hovered && display === QQC2.AbstractButton.IconOnly
                        onClicked: page.openRestore(row.modelData.id)
                    }
                }
            }
        }

        // SAKO Terminal Theme keeps its own backups; listed here read-only.
        // With its contract v1 they are restored on the Terminal Theme page.
        readonly property bool termDrive: (((page.backend.terminal || {}).capabilities || {}).restore || {}).available === true
        Kirigami.ListSectionHeader {
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.largeSpacing
            visible: page.termBackups.length > 0
            text: parent.termDrive ? qsTr("Terminal Theme (separate project, restored on its page)")
                                   : qsTr("Terminal Theme (separate project, restored with its own script)")
        }
        QQC2.Button {
            visible: page.termBackups.length > 0 && parent.termDrive
            Layout.leftMargin: Kirigami.Units.largeSpacing
            text: qsTr("Open Terminal Theme")
            icon.name: "utilities-terminal"
            onClicked: applicationWindow().show("terminal")
        }
        Repeater {
            model: page.termBackups.slice().reverse()
            delegate: ColumnLayout {
                required property var modelData
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.largeSpacing
                Layout.rightMargin: Kirigami.Units.largeSpacing
                Layout.topMargin: Kirigami.Units.smallSpacing
                spacing: 0
                Accessible.role: Accessible.StaticText
                Accessible.name: modelData.id + ", " + (modelData.reason || "")
                QQC2.Label { textFormat: Text.PlainText; text: modelData.date || modelData.id; font.weight: Font.DemiBold }
                QQC2.Label {
                    textFormat: Text.PlainText
                    text: modelData.id + " · " + (modelData.reason || "") + " · " + qsTr("%n file(s)", "", modelData.files || 0)
                    color: applicationWindow().secondaryTextColor
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
            }
        }
        Disclosure {
            Layout.margins: Kirigami.Units.smallSpacing
            title: qsTr("How to restore and where backups are kept")
            QQC2.Label {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                visible: !!(page.backend.detect.paths)
                text: qsTr("Desktop backups are stored in %1/transactions. Whole-file safety copies there are never restored automatically; they are for manual recovery.")
                      .arg(page.backend.detect.paths ? page.backend.detect.paths.state : "")
            }
            CommandRow {
                backend: page.backend
                visible: command !== "" && page.termBackups.length > 0
                label: qsTr("Terminal theme backups are restored with its own script in a terminal. List them:")
                command: ((page.backend.terminal || {}).commands || {}).backups || ""
            }
            CommandRow {
                backend: page.backend
                visible: command !== "" && page.termBackups.length > 0
                label: qsTr("Then restore one (replace <ID>):")
                command: ((page.backend.terminal || {}).commands || {}).restore || ""
            }
        }
    }
}
