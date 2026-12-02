// SPDX-License-Identifier: AGPL-3.0-or-later
// The change plan (`plan --json`), the confirmation and the result. Apply
// runs `install --yes --expect-plan <fingerprint>`: the engine applies this
// exact plan or nothing.
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ScrollablePage {
    id: page
    required property QtObject backend
    title: qsTr("Review changes")

    readonly property var plan: backend.plan || ({})
    readonly property bool loaded: plan.steps !== undefined
    readonly property var steps: plan.steps || []
    readonly property var blockers: plan.blockers || []
    readonly property bool applicable: loaded && steps.length > 0 && blockers.length === 0 && !backend.busy
    readonly property var result: backend.result || ({})
    readonly property bool showResult: result.command === "install"

    function describe(step) {
        if (step.kind === "setting") {
            var cur = step.current == null ? qsTr("not set") : step.current
            var want = step.desired == null ? qsTr("removed") : step.desired
            return qsTr("%1: %2 → %3").arg(step.target).arg(cur).arg(want)
        }
        if (step.kind === "asset")
            return (step.current ? qsTr("Replace %1") : qsTr("Install %1")).arg(step.target)
        return qsTr("Run %1").arg(step.target)
    }
    function stepsOf(cid) { return steps.filter(s => s.component === cid) }

    actions: [
        Kirigami.Action {
            text: qsTr("Apply…")
            icon.name: "dialog-ok-apply"
            enabled: page.applicable
            shortcut: "Ctrl+Shift+Return"
            onTriggered: confirm.open()
        }
    ]

    Kirigami.PromptDialog {
        id: confirm
        title: qsTr("Apply %n change(s)?", "", page.steps.length)
        subtitle: qsTr("Components: %1.\nThe current settings are backed up first. After applying, every change is verified; if anything fails, the previous state is restored automatically. You can undo it later in Backups.")
                  .arg((page.plan.components || []).filter(c => (page.plan.up_to_date || []).indexOf(c) < 0).join(", "))
        standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
        onAccepted: page.backend.apply()
    }

    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing

        // Result of the last apply (the plan is cleared after success).
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.showResult
            type: page.result.data && page.result.data.status === "installed" ? Kirigami.MessageType.Positive
                  : page.result.data && page.result.data.status === "nothing-to-do" ? Kirigami.MessageType.Information
                  : Kirigami.MessageType.Error
            text: {
                var d = page.result.data
                if (!page.showResult) return ""
                if (page.result.error) return page.result.error
                if (d.status === "installed")
                    return qsTr("Applied and verified (transaction %1). Undo: Backups → %1.").arg(d.tx)
                if (d.status === "nothing-to-do") return qsTr("Nothing to do: everything is up to date.")
                return qsTr("Failed: %1").arg(d.error || d.status)
            }
            actions: [
                Kirigami.Action {
                    text: qsTr("Open backups")
                    icon.name: "document-revert"
                    visible: page.showResult && page.result.data && page.result.data.tx !== undefined
                    onTriggered: applicationWindow().show("backups")
                }
            ]
        }
        Repeater {
            model: page.showResult && page.result.data && page.result.data.restore
                   ? page.result.data.restore.restored.concat(page.result.data.restore.errors) : []
            delegate: QQC2.Label {
                textFormat: Text.PlainText
                required property string modelData
                text: "• " + modelData
                wrapMode: Text.WrapAnywhere
                Layout.fillWidth: true
            }
        }

        Kirigami.PlaceholderMessage {
            Layout.fillWidth: true
            visible: !page.loaded && !page.plan.error && !page.showResult
            text: qsTr("Planning…")
        }
        Kirigami.PlaceholderMessage {
            Layout.fillWidth: true
            visible: page.showResult && !page.loaded
            text: qsTr("Select components to plan the next change.")
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.plan.error !== undefined
            type: Kirigami.MessageType.Error
            text: page.plan.error || ""
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.blockers.length > 0
            type: Kirigami.MessageType.Error
            text: qsTr("Nothing can be applied until this is solved:\n• %1").arg(page.blockers.join("\n• "))
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: (page.plan.warnings || []).length > 0
            type: Kirigami.MessageType.Warning
            text: (page.plan.warnings || []).join("\n")
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.loaded && page.steps.length === 0 && page.blockers.length === 0
            type: Kirigami.MessageType.Positive
            text: qsTr("Everything selected is already installed and up to date.")
        }

        QQC2.Label {
            textFormat: Text.PlainText
            visible: page.loaded && page.steps.length > 0
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: qsTr("%n change(s) for your user account only; no administrator rights are needed. Nothing changes until you choose Apply.", "", page.steps.length)
        }

        Repeater {
            model: page.loaded ? page.plan.components : []
            delegate: ColumnLayout {
                id: group
                required property string modelData
                readonly property var mine: page.stepsOf(modelData)
                readonly property bool upToDate: (page.plan.up_to_date || []).indexOf(modelData) >= 0
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing
                Kirigami.ListSectionHeader {
                    Layout.fillWidth: true
                    text: group.modelData + (group.upToDate ? qsTr(" (up to date)")
                                             : page.backend.planIds.indexOf(group.modelData) < 0 ? qsTr(" (required by your selection)") : "")
                }
                Repeater {
                    model: group.mine
                    delegate: RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.leftMargin: Kirigami.Units.largeSpacing
                        Kirigami.Icon {
                            source: modelData.kind === "setting" ? "configure" : modelData.kind === "asset" ? "document-save" : "run-build"
                            implicitWidth: Kirigami.Units.iconSizes.small
                            implicitHeight: implicitWidth
                            Accessible.ignored: true
                        }
                        QQC2.Label {
                            textFormat: Text.PlainText
                            text: page.describe(modelData)
                            wrapMode: Text.WrapAnywhere
                            Layout.fillWidth: true
                        }
                    }
                }
            }
        }

        QQC2.Button {
            visible: page.loaded && page.steps.length > 0
            text: qsTr("Apply…")
            icon.name: "dialog-ok-apply"
            highlighted: true
            enabled: page.applicable
            onClicked: confirm.open()
        }

        // Complete SAKO experience: the terminal theme is a second step with
        // its own plan, confirmation and backup, on its own page.
        Kirigami.Separator {
            Layout.fillWidth: true
            visible: applicationWindow().includeTerminal
        }
        Kirigami.Heading {
            level: 3
            visible: applicationWindow().includeTerminal
            text: qsTr("Step 2: terminal theme (separate)")
        }
        QQC2.Label {
            textFormat: Text.PlainText
            visible: applicationWindow().includeTerminal
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            readonly property var t: page.backend.terminal || ({})
            text: !t.project ? qsTr("Terminal theme status: loading…")
                  : t.installed ? qsTr("SAKO Terminal Theme %1 is already installed. Nothing to do here; check it on the Terminal Theme page.").arg(t.installed_version)
                  : !t.checkout ? qsTr("SAKO Terminal Theme was not found. See the Terminal Theme page for where to get it.")
                  : ((t.capabilities || {}).install || {}).available
                  ? qsTr("After step 1, open the Terminal Theme page, choose your terminals and review its plan there. Its own installer backs up the files it changes and restores them if its check fails. It is not part of the desktop change above and is undone separately.")
                  : qsTr("After step 1, install it with its own installer in a terminal (the Terminal Theme page has the command). It shows its own plan, asks once, backs up the files it changes and restores them if its check fails. It is not part of the desktop change above and is undone separately.")
        }
        QQC2.Button {
            visible: applicationWindow().includeTerminal
            text: qsTr("Open Terminal Theme")
            icon.name: "utilities-terminal"
            onClicked: applicationWindow().show("terminal")
        }
    }
}
