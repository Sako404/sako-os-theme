// SPDX-License-Identifier: AGPL-3.0-or-later
// Review a restore before it happens: `restore <tx> --dry-run` or
// `uninstall <ids> --dry-run`, then confirm. Settings the user changed after
// installation are kept (the GUI never offers --force).
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ScrollablePage {
    id: page
    required property QtObject backend
    readonly property var rp: backend.restorePlan || ({})
    readonly property bool isUninstall: rp.uninstall !== undefined
    readonly property bool ready: !rp.loading && !rp.error && (rp.dry_run === true)
    readonly property var willRestore: rp.restored || []
    readonly property var willSkip: rp.skipped || []
    readonly property var problems: rp.errors || []
    readonly property var txs: rp.transactions || []
    readonly property bool restorable: ready && !backend.busy && problems.length === 0
                                       && (isUninstall ? txs.length > 0 : willRestore.length > 0)
    readonly property bool done: rp.tx === undefined && rp.uninstall === undefined

    title: isUninstall ? qsTr("Restore originals") : qsTr("Restore %1").arg(rp.tx || "")

    actions: [
        Kirigami.Action {
            text: qsTr("Restore…")
            icon.name: "document-revert"
            enabled: page.restorable
            onTriggered: confirm.open()
        }
    ]

    Kirigami.PromptDialog {
        id: confirm
        title: page.isUninstall ? qsTr("Restore the original settings?") : qsTr("Restore transaction %1?").arg(page.rp.tx || "")
        subtitle: page.isUninstall
                  ? qsTr("Components: %1. Every SAKO transaction that touched them is undone, newest first.").arg((page.rp.uninstall || []).join(", "))
                  : qsTr("%n item(s) will be put back as they were before this transaction.", "", page.willRestore.length)
        standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
        onAccepted: page.isUninstall ? page.backend.uninstall() : page.backend.restore(page.rp.tx)
    }

    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing

        Kirigami.PlaceholderMessage {
            Layout.fillWidth: true
            visible: page.rp.loading === true
            text: qsTr("Checking what would be restored…")
        }
        Kirigami.PlaceholderMessage {
            Layout.fillWidth: true
            visible: page.done
            text: qsTr("Restore finished. The result is in the notification and in the Backups list.")
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.rp.error !== undefined
            type: Kirigami.MessageType.Error
            text: page.rp.error || ""
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.problems.length > 0
            type: Kirigami.MessageType.Error
            text: qsTr("This restore cannot run safely:\n• %1").arg(page.problems.join("\n• "))
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.ready && !page.isUninstall && page.willRestore.length === 0 && page.problems.length === 0
            type: Kirigami.MessageType.Information
            text: qsTr("Nothing to restore: this transaction is already undone or everything was changed since.")
        }
        QQC2.Label {
            textFormat: Text.PlainText
            visible: page.ready
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: qsTr("Dry run: nothing has been changed yet.")
            color: applicationWindow().secondaryTextColor
        }

        Kirigami.ListSectionHeader {
            Layout.fillWidth: true
            visible: page.isUninstall && page.txs.length > 0
            text: qsTr("Transactions to undo, newest first")
        }
        Repeater {
            model: page.isUninstall ? page.txs : []
            delegate: QQC2.Label {
                textFormat: Text.PlainText
                required property var modelData
                Layout.leftMargin: Kirigami.Units.largeSpacing
                text: modelData.tx + " — " + modelData.components.join(", ")
            }
        }

        Kirigami.ListSectionHeader {
            Layout.fillWidth: true
            visible: page.willRestore.length > 0
            text: qsTr("Will be restored")
        }
        Repeater {
            model: page.willRestore
            delegate: QQC2.Label {
                textFormat: Text.PlainText
                required property string modelData
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.largeSpacing
                wrapMode: Text.WrapAnywhere
                text: "• " + modelData
            }
        }
        Kirigami.ListSectionHeader {
            Layout.fillWidth: true
            visible: page.willSkip.length > 0
            text: qsTr("Kept as you changed them")
        }
        Repeater {
            model: page.willSkip
            delegate: QQC2.Label {
                textFormat: Text.PlainText
                required property string modelData
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.largeSpacing
                wrapMode: Text.WrapAnywhere
                text: "• " + modelData
            }
        }

        QQC2.Button {
            visible: page.ready
            text: qsTr("Restore…")
            icon.name: "document-revert"
            enabled: page.restorable
            onClicked: confirm.open()
        }
    }
}
