// SPDX-License-Identifier: AGPL-3.0-or-later
// Desktop Theme: pick KDE components, preview them, review the plan.
// Preview and the change plan open as the next column. System components
// (boot screen) are listed behind a disclosure with their own commands only:
// the GUI never runs privileged steps. The terminal theme has its own page.
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ScrollablePage {
    id: page
    objectName: "componentsPage"
    required property QtObject backend
    title: qsTr("Desktop Theme")

    property var selected: ({})
    // "complete" when started from "Complete SAKO experience": the review
    // then shows the terminal theme as a separate second step.
    property string mode: applicationWindow().includeTerminal ? "complete" : "custom"
    readonly property var all: backend.components || []
    readonly property var userComps: all.filter(c => c.scope === "user")
    readonly property var systemComps: all.filter(c => c.scope === "system")
    readonly property var statusOf: (backend.status.components || ({}))
    readonly property var selectedIds: userComps.map(c => c.id).filter(id => selected[id] === true)
    readonly property var selectedInstalled: selectedIds.filter(id => statusOf[id] && statusOf[id].installed)
    readonly property bool development: backend.about.mode === "development"

    function setSelected(id, on) {
        var copy = Object.assign({}, selected)
        copy[id] = on
        selected = copy
    }
    // "explicit" components (the logout screen overrides a session
    // service) are never ticked in bulk, only one by one; same as --all.
    function selectAll(on) {
        var copy = {}
        for (var c of userComps) copy[c.id] = on && !c.explicit
        selected = copy
    }
    function openReview() {
        backend.makePlan(selectedIds)
        applicationWindow().pushAfter(page, "ReviewPage.qml")
    }
    function openPreview(id) {
        backend.loadPreview(id)
        applicationWindow().pushAfter(page, "PreviewPage.qml")
    }
    // complete: every desktop component + the terminal theme as a second,
    // separate step; desktop: desktop only; custom: the user's own
    // selection. ("terminal" is handled by Main.navigate: its own page.)
    function setMode(m) {
        mode = m
        applicationWindow().includeTerminal = (m === "complete")
        if (m === "complete" || m === "desktop") selectAll(true)
        else if (m === "custom") selectAll(false)
    }
    function toCustom() {
        if (mode === "complete") return  // still the first step of the complete experience
        mode = "custom"
    }
    function openUninstall() {
        backend.previewUninstall(selectedInstalled)
        applicationWindow().pushAfter(page, "RestorePage.qml")
    }
    function stateText(id) {
        var s = statusOf[id]
        if (!s) return ""
        if (!s.installed) return qsTr("Not installed")
        if ((s.drift || []).length > 0) return qsTr("Changed since installation")
        if (s.update_available) return qsTr("Update available (%1)").arg(s.available_version)
        return qsTr("Installed")
    }

    actions: [
        Kirigami.Action {
            text: qsTr("Review changes…")
            icon.name: "dialog-ok-apply"
            enabled: page.selectedIds.length > 0 && !page.backend.busy
            shortcut: "Ctrl+Return"
            tooltip: qsTr("Show what installing the selected components would change (changes nothing yet)")
            onTriggered: page.openReview()
        },
        Kirigami.Action {
            text: qsTr("Select all")
            icon.name: "edit-select-all"
            displayHint: Kirigami.DisplayHint.AlwaysHide
            onTriggered: page.selectAll(true)
        },
        Kirigami.Action {
            text: qsTr("Clear selection")
            icon.name: "edit-select-none"
            enabled: page.selectedIds.length > 0
            displayHint: Kirigami.DisplayHint.AlwaysHide
            onTriggered: page.selectAll(false)
        },
        Kirigami.Action {
            text: qsTr("Restore original settings…")
            icon.name: "document-revert"
            tooltip: qsTr("Return the selected installed components to the settings saved before SAKO")
            enabled: page.selectedInstalled.length > 0 && !page.backend.busy
            displayHint: Kirigami.DisplayHint.AlwaysHide
            onTriggered: page.openUninstall()
        }
    ]

    ColumnLayout {
        spacing: 0

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            Layout.margins: Kirigami.Units.smallSpacing
            visible: page.mode === "complete"
            type: Kirigami.MessageType.Information
            text: qsTr("Complete SAKO experience, step 1 of 2: the desktop components below. Step 2 is the terminal theme, a separate project with its own installer and backup; the two are not one transaction and are undone separately.")
            actions: [
                Kirigami.Action {
                    text: qsTr("Terminal Theme")
                    icon.name: "utilities-terminal"
                    onTriggered: applicationWindow().show("terminal")
                }
            ]
        }

        QQC2.Label {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            Layout.margins: Kirigami.Units.largeSpacing
            wrapMode: Text.Wrap
            visible: page.userComps.length > 0
            text: qsTr("Select what you want, then choose Review changes. Changes apply to your user account only; no administrator password is needed.")
        }

        Kirigami.ListSectionHeader {
            Layout.fillWidth: true
            text: qsTr("KDE Plasma")
        }

        Kirigami.PlaceholderMessage {
            Layout.fillWidth: true
            visible: page.userComps.length === 0
            text: page.backend.loading ? qsTr("Loading…") : qsTr("No components found")
            explanation: page.backend.loading ? "" : qsTr("The program's component files could not be read. Diagnostics shows details.")
        }

        Repeater {
            model: page.userComps
            delegate: QQC2.ItemDelegate {
                id: row
                required property var modelData
                readonly property string stateLabel: page.stateText(modelData.id)
                Layout.fillWidth: true
                // The whole row toggles the checkbox (mouse, Space, Enter).
                onClicked: { page.toCustom(); page.setSelected(modelData.id, !(page.selected[modelData.id] === true)) }
                Accessible.name: modelData.name + (stateLabel ? ", " + stateLabel : "")
                Accessible.description: modelData.description
                contentItem: RowLayout {
                    spacing: Kirigami.Units.largeSpacing
                    QQC2.CheckBox {
                        checked: page.selected[row.modelData.id] === true
                        onToggled: { page.toCustom(); page.setSelected(row.modelData.id, checked) }
                        Accessible.name: qsTr("Select %1").arg(row.modelData.name)
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Kirigami.Units.smallSpacing
                        QQC2.Label {
                            textFormat: Text.PlainText
                            text: row.modelData.name
                            font.weight: Font.DemiBold
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                        }
                        QQC2.Label {
                            textFormat: Text.PlainText
                            text: row.modelData.description
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                            color: applicationWindow().secondaryTextColor
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: Kirigami.Units.smallSpacing
                            Kirigami.Chip {
                                text: row.stateLabel
                                visible: text !== ""
                                closable: false; checkable: false
                                activeFocusOnTab: false
                                icon.name: text === qsTr("Installed") ? "emblem-ok-symbolic"
                                         : text === qsTr("Not installed") ? "" : "emblem-warning"
                            }
                            Kirigami.Chip {
                                visible: row.modelData.optional
                                text: qsTr("Optional")
                                closable: false; checkable: false
                                activeFocusOnTab: false
                            }
                            Kirigami.Chip {
                                visible: row.modelData.explicit === true
                                text: qsTr("Only when picked")
                                closable: false; checkable: false
                                activeFocusOnTab: false
                            }
                            Kirigami.Chip {
                                visible: row.modelData.depends_on.length > 0
                                text: qsTr("Includes %1").arg(row.modelData.depends_on.join(", "))
                                closable: false; checkable: false
                                activeFocusOnTab: false
                            }
                        }
                    }
                    QQC2.Button {
                        text: qsTr("Preview")
                        icon.name: "view-preview"
                        display: page.width < Kirigami.Units.gridUnit * 22 ? QQC2.AbstractButton.IconOnly
                                                                            : QQC2.AbstractButton.TextBesideIcon
                        Accessible.name: qsTr("Preview %1").arg(row.modelData.name)
                        QQC2.ToolTip.text: Accessible.name
                        QQC2.ToolTip.visible: hovered && display === QQC2.AbstractButton.IconOnly
                        onClicked: page.openPreview(row.modelData.id)
                    }
                }
            }
        }

        QQC2.Button {
            Layout.alignment: Qt.AlignRight
            Layout.margins: Kirigami.Units.largeSpacing
            text: page.selectedIds.length > 0 ? qsTr("Review %n change(s)…", "", page.selectedIds.length)
                                              : qsTr("Review changes…")
            icon.name: "dialog-ok-apply"
            highlighted: true
            visible: page.userComps.length > 0
            enabled: page.selectedIds.length > 0 && !page.backend.busy
            onClicked: page.openReview()
        }

        // System components: no action button; commands and recovery notes
        // only, behind a disclosure (they change the boot process).
        Disclosure {
            Layout.margins: Kirigami.Units.smallSpacing
            visible: page.systemComps.length > 0
            title: qsTr("System components (advanced, need administrator rights)")

            QQC2.Label {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: qsTr("These change how the computer starts. They are never installed from this window, are not part of any installation mode, and each needs its own decision.")
            }
            Repeater {
                model: page.systemComps
                delegate: ColumnLayout {
                    id: sysRow
                    required property var modelData
                    readonly property string command: (page.development ? "sudo bin/sako-theme" : "sudo sako-theme")
                                                      + " system " + modelData.id + (modelData.id === "plymouth" ? " preflight" : " plan")
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing
                    QQC2.Label { textFormat: Text.PlainText; text: sysRow.modelData.name; font.weight: Font.DemiBold }
                    QQC2.Label {
                        textFormat: Text.PlainText
                        text: sysRow.modelData.description
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                        color: applicationWindow().secondaryTextColor
                    }
                    QQC2.Label {
                        textFormat: Text.PlainText
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        text: {
                            var p = page.backend.plymouth || {}
                            if (sysRow.modelData.id !== "plymouth") return qsTr("Status: run the command below (read-only).")
                            if (p.error) return qsTr("Status unavailable: %1").arg(p.error)
                            if (p.configured_theme === undefined) return qsTr("Status: checking…")
                            return qsTr("Current boot screen: %1. SAKO boot screen installed: %2.")
                                   .arg(p.configured_theme || qsTr("unknown"))
                                   .arg(p.sako_installed ? qsTr("yes") : qsTr("no"))
                        }
                    }
                    CommandRow {
                        backend: page.backend
                        label: qsTr("Read the recovery notes first (%1), then check the system in a terminal:")
                               .arg((page.backend.about.docs_dir || "docs") + "/recovery/" + sysRow.modelData.id.toUpperCase() + ".md")
                        command: sysRow.command
                    }
                }
            }
        }
    }
}
