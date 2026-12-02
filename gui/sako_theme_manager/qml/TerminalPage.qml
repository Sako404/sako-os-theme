// SPDX-License-Identifier: AGPL-3.0-or-later
// SAKO Terminal Theme, a separate project with its own installer, backups
// and restore. This page shows `sako-theme terminal status` and can run its
// read-only check (`sako-theme terminal verify`). When the terminal theme
// offers its contract v1 (release 1.1.0 and newer), install, restore and
// uninstall run through its own scripts: plan -> confirm -> apply with the
// plan's fingerprint; restore and uninstall show their preview first. Older
// copies get its own commands to copy. Paths and raw values are under
// "Details".
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ScrollablePage {
    id: page
    objectName: "terminalPage"
    required property QtObject backend
    title: qsTr("Terminal Theme")

    readonly property var t: backend.terminal || ({})
    readonly property bool ready: t.project !== undefined
    readonly property bool found: ready && !!t.checkout
    readonly property var caps: t.capabilities || ({})
    readonly property var cmds: t.commands || ({})
    readonly property var verify: backend.terminalVerify || ({})
    readonly property bool canVerify: caps.verify !== undefined && caps.verify.available === true
    readonly property var changedFiles: (t.managed || []).filter(m => m.state === "edited" || m.state === "missing")
    readonly property var brandDiff: (t.brand || []).filter(b => !b.match)
    readonly property bool canDrive: caps.install !== undefined && caps.install.available === true
    readonly property var tplan: backend.terminalPlan || ({})
    readonly property var tres: tplan.result || ({})
    readonly property var tprev: backend.terminalPreview || ({})
    property var chosen: []
    property bool coreOnly: false

    function toggle(name, on) {
        const rest = page.chosen.filter(n => n !== name)
        page.chosen = on ? rest.concat([name]) : rest
        page.backend.clearTerminalPlan()
    }
    readonly property var terminalNames: ({ "konsole": "Konsole", "kitty": "Kitty", "alacritty": "Alacritty",
                                            "wezterm": "WezTerm" })
    readonly property var stepNames: ({ "create": qsTr("create"), "update": qsTr("update"), "replace": qsTr("replace"),
                                        "set": qsTr("set"), "unchanged": qsTr("unchanged"),
                                        "skip-modified": qsTr("kept (you edited it)") })

    function statusText() {
        if (t.error) return qsTr("Status unavailable")
        if (!ready) return qsTr("Checking…")
        if (t.compatible === false) return qsTr("Version %1 is not supported by this app; status only")
                                           .arg(t.installed_version || (t.checkout ? t.checkout.version : "?"))
        if (t.installed) {
            if (changedFiles.length > 0) return qsTr("Installed (%1), %n file(s) changed since then", "", changedFiles.length)
                                                 .arg(t.installed_version)
            if (t.update_available) return qsTr("Installed (%1), version %2 available").arg(t.installed_version).arg(t.checkout.version)
            return qsTr("Installed (%1)").arg(t.installed_version)
        }
        return found ? qsTr("Not installed (version %1 available)").arg(t.checkout.version) : qsTr("Not installed")
    }
    function sourceText() {
        if (!t.checkout) return ""
        return ({ "git": qsTr("a copy of its source code (git)"), "package": qsTr("a system package"),
                  "folder": qsTr("an unpacked release") })[t.checkout.kind] || qsTr("a folder")
    }
    // Order the user would follow: look first, then change, then check.
    readonly property var commandOrder: [
        ["plan", qsTr("Show what it would change (changes nothing)")],
        ["install", qsTr("Install or re-apply (shows its plan, asks once, backs up, verifies)")],
        ["update", qsTr("Update to the latest version")],
        ["verify", qsTr("Check the installation")],
        ["backups", qsTr("List its backups")],
        ["restore", qsTr("Restore a backup (replace <ID> with one from the list)")],
        ["uninstall", qsTr("Uninstall")],
        ["get", qsTr("Get the source code")]
    ]
    readonly property var capOrder: [
        ["detect", qsTr("Detect")], ["version", qsTr("Version")], ["compatibility", qsTr("Compatibility")],
        ["preview", qsTr("Preview")], ["verify", qsTr("Check")], ["plan", qsTr("Plan")],
        ["install", qsTr("Install")], ["restore", qsTr("Restore")], ["uninstall", qsTr("Uninstall")]
    ]


    Kirigami.PromptDialog {
        id: confirmInstall
        objectName: "terminalConfirmInstall"
        title: qsTr("Install SAKO Terminal Theme?")
        subtitle: qsTr("Exactly the plan shown: %n change(s). It backs up every file first, checks the result and restores the previous state itself if the check fails.", "",
                       (page.tres.steps || []).filter(s => s.status !== "unchanged" && s.status !== "skip-modified").length)
        standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
        onAccepted: page.backend.applyTerminalPlan()
    }
    Kirigami.PromptDialog {
        id: confirmPreview
        objectName: "terminalConfirmPreview"
        title: page.tprev.kind === "uninstall" ? qsTr("Uninstall SAKO Terminal Theme?")
                                              : qsTr("Restore its backup %1?").arg(page.tprev.id || "")
        subtitle: page.tprev.kind === "uninstall"
                  ? qsTr("Its files are removed and its settings reset; files you edited are kept. It makes a backup first.")
                  : qsTr("Its files are put back as they were in that backup. It makes a backup of the current state first.")
        standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
        onAccepted: page.backend.confirmTerminalPreview()
    }

    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing

        // ------------------------------------------------------------ header
        RowLayout {
            spacing: Kirigami.Units.largeSpacing
            Layout.topMargin: Kirigami.Units.largeSpacing
            Kirigami.Icon {
                source: "utilities-terminal"
                implicitWidth: Kirigami.Units.iconSizes.large
                implicitHeight: implicitWidth
                Accessible.ignored: true
            }
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Kirigami.Heading { text: qsTr("SAKO Terminal Theme"); level: 2; Layout.fillWidth: true; wrapMode: Text.Wrap }
                QQC2.Label {
                    textFormat: Text.PlainText
                    text: page.statusText()
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }
        }
        QQC2.Label {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: qsTr("A three-line Fish + Starship prompt with the SAKO colours, plus matching colours and font for Konsole, Kitty, Alacritty or WezTerm. Your own Fish settings, aliases and functions are not changed. It is a separate project with its own installer, backups and restore.")
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.t.error !== undefined
            type: Kirigami.MessageType.Error
            text: qsTr("Status unavailable: %1").arg(page.t.error || "")
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.ready && page.t.compatible === false
            type: Kirigami.MessageType.Warning
            text: page.t.compatibility || ""
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.changedFiles.length > 0
            type: Kirigami.MessageType.Warning
            text: qsTr("%n of its files were edited or removed since it was installed. Run the check for details; re-installing replaces edited files only with its --force option, after a backup.", "", page.changedFiles.length)
        }

        // ------------------------------------------------------------- check
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.verify.loading === true || page.verify.ok !== undefined
            type: page.verify.loading ? Kirigami.MessageType.Information
                  : page.verify.ok ? Kirigami.MessageType.Positive
                  : Kirigami.MessageType.Warning
            text: page.verify.loading ? qsTr("Running its check…")
                  : page.verify.ok ? qsTr("Check passed: the prompt, colours and files are as installed.")
                  : page.verify.error ? qsTr("The check could not run: %1").arg(page.verify.error)
                  : qsTr("The check reported problems. See the output below.")
        }
        Disclosure {
            visible: (page.verify.output || "") !== ""
            expanded: page.verify.ok === false
            title: qsTr("Output of the check")
            QQC2.ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: Kirigami.Units.gridUnit * 12
                Kirigami.SelectableLabel {
                    text: page.verify.output || ""
                    font.family: "monospace"
                    wrapMode: Text.WrapAnywhere
                    Accessible.name: qsTr("Output of its check")
                }
            }
        }
        QQC2.Button {
            visible: page.canVerify
            text: qsTr("Check now")
            icon.name: "checkmark"
            enabled: !page.verify.loading
            onClicked: page.backend.verifyTerminal()
            Accessible.description: qsTr("Runs the terminal theme's own read-only check; changes nothing")
        }

        // ------------------------------------------ install through its contract
        Kirigami.ListSectionHeader {
            Layout.fillWidth: true
            visible: page.canDrive
            text: page.t.installed ? qsTr("Re-apply or change terminals") : qsTr("Install")
        }
        QQC2.Label {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            visible: page.canDrive
            text: qsTr("Choose the terminals to colour. Its installer never installs programs from here: Fish and Starship must already be installed.")
        }
        Flow {
            Layout.fillWidth: true
            spacing: Kirigami.Units.largeSpacing
            visible: page.canDrive
            Repeater {
                model: page.t.terminals || []
                delegate: QQC2.CheckBox {
                    required property string modelData
                    objectName: "terminalChoice_" + modelData
                    text: page.terminalNames[modelData] || modelData
                    enabled: !page.coreOnly && !page.backend.busy
                    checked: page.chosen.indexOf(modelData) >= 0
                    onToggled: page.toggle(modelData, checked)
                }
            }
            QQC2.CheckBox {
                objectName: "terminalCoreOnly"
                text: qsTr("Prompt only (no terminal colours)")
                enabled: !page.backend.busy
                checked: page.coreOnly
                onToggled: { page.coreOnly = checked; page.backend.clearTerminalPlan() }
            }
        }
        QQC2.Button {
            objectName: "terminalShowPlan"
            visible: page.canDrive
            text: qsTr("Show what it would change")
            icon.name: "view-list-details"
            enabled: !page.backend.busy && !page.tplan.loading && (page.coreOnly || page.chosen.length > 0)
            onClicked: page.backend.makeTerminalPlan(page.chosen, page.coreOnly)
            Accessible.description: qsTr("Runs its installer's dry run; changes nothing")
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.canDrive && (page.tplan.loading === true || (page.tplan.error || "") !== ""
                                       || page.tplan.status === "blocked")
            type: page.tplan.loading ? Kirigami.MessageType.Information : Kirigami.MessageType.Error
            text: page.tplan.loading ? qsTr("Asking its installer for a plan…")
                  : page.tplan.status === "blocked"
                  ? qsTr("Blocked: install these programs yourself first, then show the plan again: %1")
                        .arg(((page.tres.deps || {}).missing || []).join(", "))
                  : qsTr("No plan: %1").arg(page.tplan.error || "")
        }
        ColumnLayout {
            Layout.fillWidth: true
            visible: page.canDrive && page.tplan.status === "planned"
            spacing: Kirigami.Units.smallSpacing
            Repeater {
                model: page.tres.steps || []
                delegate: QQC2.Label {
                    required property var modelData
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: "• " + (modelData.label || modelData.target) + " — " + (page.stepNames[modelData.status] || modelData.status)
                    color: modelData.status === "unchanged" ? applicationWindow().secondaryTextColor : Kirigami.Theme.textColor
                }
            }
            QQC2.Label {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                visible: ((page.tres.deps || {}).missing || []).length > 0
                color: applicationWindow().secondaryTextColor
                text: qsTr("Not installed: %1 (icons show as boxes until a Nerd Font is installed).")
                      .arg(((page.tres.deps || {}).missing || []).join(", "))
            }
            QQC2.Button {
                objectName: "terminalApply"
                text: qsTr("Install…")
                icon.name: "dialog-ok-apply"
                // Bound to the plan itself so it re-evaluates; the backend checks again.
                enabled: page.tplan.status === "planned" && /^[0-9a-f]{64}$/.test(page.tres.fingerprint || "") && !page.backend.busy
                onClicked: confirmInstall.open()
            }
        }

        // -------------------------------------- restore and uninstall previews
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.canDrive && (page.tprev.loading === true || (page.tprev.error || "") !== "")
            type: page.tprev.loading ? Kirigami.MessageType.Information : Kirigami.MessageType.Error
            text: page.tprev.loading ? qsTr("Checking what it would change…") : qsTr("No preview: %1").arg(page.tprev.error || "")
        }
        ColumnLayout {
            Layout.fillWidth: true
            visible: page.canDrive && page.tprev.result !== undefined
            spacing: Kirigami.Units.smallSpacing
            Kirigami.Heading {
                level: 4
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: page.tprev.kind === "uninstall" ? qsTr("Uninstall would change:") : qsTr("Restoring %1 would change:").arg(page.tprev.id || "")
            }
            Repeater {
                model: ((page.tprev.result || {}).files || [])
                delegate: QQC2.Label {
                    required property var modelData
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    wrapMode: Text.WrapAnywhere
                    text: "• " + modelData.action + "  " + modelData.path
                }
            }
            Repeater {
                model: ((page.tprev.result || {}).kept || [])
                delegate: QQC2.Label {
                    required property string modelData
                    textFormat: Text.PlainText
                    Layout.fillWidth: true
                    wrapMode: Text.WrapAnywhere
                    color: applicationWindow().secondaryTextColor
                    text: "• " + qsTr("kept") + "  " + modelData
                }
            }
            RowLayout {
                QQC2.Button {
                    objectName: "terminalConfirmChange"
                    text: page.tprev.kind === "uninstall" ? qsTr("Uninstall…") : qsTr("Restore…")
                    icon.name: page.tprev.kind === "uninstall" ? "edit-delete" : "document-revert"
                    enabled: !page.backend.busy
                    onClicked: confirmPreview.open()
                }
                QQC2.Button {
                    text: qsTr("Cancel")
                    onClicked: page.backend.clearTerminalPreview()
                }
            }
        }
        Kirigami.ListSectionHeader {
            Layout.fillWidth: true
            visible: page.canDrive && (page.t.installed || (page.t.backups || []).length > 0)
            text: qsTr("Restore or uninstall")
        }
        Repeater {
            model: page.canDrive ? (page.t.backups || []).slice().reverse() : []
            delegate: StatusRow {
                required property var modelData
                iconName: "document-revert"
                title: qsTr("Its backup %1").arg(modelData.id)
                subtitle: qsTr("%1, %n file(s)", "", modelData.files || 0).arg(modelData.reason || "")
                buttonText: qsTr("Show restore")
                onActivated: page.backend.previewTerminalRestore(modelData.id)
            }
        }
        QQC2.Button {
            objectName: "terminalUninstall"
            visible: page.canDrive && page.t.installed === true
            text: qsTr("Show what uninstall would change")
            icon.name: "edit-delete"
            enabled: !page.backend.busy
            onClicked: page.backend.previewTerminalUninstall()
        }

        // ----------------------------------------------- what can be done here
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.ready && page.t.error === undefined && text !== ""
            type: Kirigami.MessageType.Information
            text: !page.found
                  ? qsTr("It is not on this computer. Get it only from its official project page: download a release archive and its SHA256SUMS file, check the archive with “sha256sum -c SHA256SUMS”, unpack it and run its install.sh in a terminal. It asks once, backs up everything it touches and checks the result. This app never downloads or runs it for you; afterwards this page shows its state and can manage it.")
                  : page.canDrive
                  ? ""
                  : qsTr("Installing, updating, restoring and uninstalling run in a terminal with its own commands below. %1")
                        .arg(((page.t.driver || {}).reason || "") !== "" ? qsTr("Not available here: %1.").arg(page.t.driver.reason) : "")
        }
        CommandRow {
            backend: page.backend
            isLink: true
            visible: page.ready && !page.found && !!page.t.repository
            label: qsTr("Project page (releases, documentation):")
            command: page.t.repository || ""
        }

        Disclosure {
            visible: page.ready && page.t.error === undefined && Object.keys(page.cmds).length > 0
            title: page.found ? qsTr("Commands to run in a terminal") : qsTr("How to get it")
            Repeater {
                model: page.commandOrder.filter(c => page.cmds[c[0]] !== undefined)
                delegate: CommandRow {
                    required property var modelData
                    backend: page.backend
                    label: modelData[1]
                    command: page.cmds[modelData[0]]
                }
            }
        }

        // ----------------------------------------------------------- preview
        Kirigami.ListSectionHeader {
            Layout.fillWidth: true
            text: qsTr("Preview")
            visible: page.found
        }
        Image {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 30
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredHeight: status === Image.Ready ? width * implicitHeight / Math.max(1, implicitWidth) : 0
            visible: page.t.screenshot_url !== undefined && page.t.screenshot_url !== ""
            source: page.t.screenshot_url || ""
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            Accessible.role: Accessible.Graphic
            Accessible.name: qsTr("Screenshot of the SAKO prompt from the terminal theme's documentation")
        }
        Flow {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing
            visible: page.found
            Repeater {
                model: page.t.palette || []
                delegate: ColumnLayout {
                    required property var modelData
                    spacing: 0
                    width: Kirigami.Units.gridUnit * 5
                    Accessible.role: Accessible.StaticText
                    Accessible.name: modelData.key + " " + modelData.hex
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: Kirigami.Units.gridUnit * 1.5
                        color: modelData.hex
                        radius: Kirigami.Units.cornerRadius
                        border.color: Kirigami.Theme.textColor
                        border.width: 1
                    }
                    QQC2.Label {
                        textFormat: Text.PlainText
                        text: modelData.key.replace("SAKO_", "")
                        font: Kirigami.Theme.smallFont
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                    QQC2.Label {
                        textFormat: Text.PlainText
                        text: modelData.hex
                        font.family: "monospace"
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        color: applicationWindow().secondaryTextColor
                    }
                }
            }
        }
        QQC2.Label {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            visible: page.brandDiff.length > 0
            text: qsTr("Its SAKO brand colours differ from the desktop theme (%1). Details below.")
                  .arg(page.brandDiff.map(b => b.terminal_key).join(", "))
        }

        // ----------------------------------------------------------- backups
        StatusRow {
            visible: page.ready && !page.canDrive && (page.t.backups || []).length > 0
            iconName: "document-revert"
            title: qsTr("Its backups")
            subtitle: qsTr("%n backup(s), restored with its own command", "", (page.t.backups || []).length)
            buttonText: qsTr("Backups")
            onActivated: applicationWindow().show("backups")
        }

        // ------------------------------------------------- technical details
        Disclosure {
            visible: page.ready && page.t.error === undefined
            title: qsTr("Details")

            KeyValueList {
                stacked: true
                rows: !page.ready ? [] : [
                    { label: qsTr("Found as"), value: page.found ? page.sourceText() : qsTr("not found") },
                    { label: qsTr("Folder"), value: page.found ? page.t.checkout.path : qsTr("not found"), mono: page.found },
                    { label: qsTr("Installed"), value: page.t.installed ? qsTr("version %1 on %2").arg(page.t.installed_version).arg(page.t.installed_date) : qsTr("no") },
                    { label: qsTr("Compatibility"), value: page.t.compatibility || "" },
                    { label: qsTr("Fish"), value: (page.t.programs || {}).fish || qsTr("not installed") },
                    { label: qsTr("Starship"), value: (page.t.programs || {}).starship || qsTr("not installed") },
                    { label: qsTr("Automation interface"), value: page.canDrive ? qsTr("contract v%1").arg(page.t.contract)
                                                                               : ((page.t.driver || {}).reason || qsTr("none (status and check only)")) }
                ]
            }
            Repeater {
                model: page.t.problems || []
                delegate: Kirigami.InlineMessage {
                    required property var modelData
                    Layout.fillWidth: true
                    visible: true
                    type: Kirigami.MessageType.Warning
                    text: modelData
                }
            }
            KeyValueList {
                title: qsTr("Shared brand values (canonical: SAKO OS Theme tokens)")
                rows: (page.t.brand || []).map(b => ({
                    label: b.terminal_key,
                    value: b.match ? b.terminal : qsTr("%1 (desktop theme: %2)").arg(b.terminal).arg(b.os),
                    mono: true,
                    chip: b.match ? qsTr("Same") : qsTr("Differs"),
                    chipHint: b.match ? qsTr("matches %1").arg(b.token) : qsTr("differs from %1").arg(b.token)
                }))
            }
            QQC2.Label {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                visible: (page.t.local_overrides || []).length > 0
                color: applicationWindow().secondaryTextColor
                text: qsTr("Personal overrides in its local.conf: %1").arg((page.t.local_overrides || []).join(", "))
            }
            KeyValueList {
                title: qsTr("Files it manages")
                stacked: true
                rows: (page.t.managed || []).map(m => ({
                    label: m.kind + " — " + ({ "ok": qsTr("unchanged"), "edited": qsTr("edited since install"),
                                              "missing": qsTr("missing"), "present": qsTr("present") })[m.state],
                    value: m.path,
                    mono: true
                }))
            }
            KeyValueList {
                title: qsTr("What this app can do with it")
                stacked: true
                rows: page.capOrder.filter(c => page.caps[c[0]] !== undefined).map(c => ({
                    label: c[1] + " — " + (page.caps[c[0]].available ? qsTr("available") : qsTr("not available here")),
                    value: page.caps[c[0]].how
                }))
            }
        }
    }
}
