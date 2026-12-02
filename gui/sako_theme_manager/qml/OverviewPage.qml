// SPDX-License-Identifier: AGPL-3.0-or-later
// First screen: what is installed, what to do next, and the ways to start.
// Technical detail (current KDE values) is collapsed; everything else is in
// Diagnostics. Nothing here changes the system: every action opens a page
// with a plan to review first.
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ScrollablePage {
    id: page
    objectName: "overviewPage"
    required property QtObject backend
    title: qsTr("Overview")

    readonly property var comps: backend.status.components || ({})
    readonly property bool statusReady: backend.status.components !== undefined
    readonly property var userIds: Object.keys(comps).filter(id => comps[id].scope !== "system").sort()
    readonly property var installedIds: userIds.filter(id => comps[id].installed)
    readonly property var driftIds: installedIds.filter(id => (comps[id].drift || []).length > 0)
    readonly property var interrupted: backend.status.interrupted || []
    readonly property var checks: backend.doctor.checks || []
    readonly property int failCount: checks.filter(c => c.level === "fail").length
    readonly property int warnCount: checks.filter(c => c.level === "warn").length
    readonly property var term: backend.terminal || ({})
    readonly property bool termReady: term.project !== undefined || term.error !== undefined
    readonly property bool busyElsewhere: backend.status.busy === true && backend.activity === ""

    // Desktop: none / partial / all, and whether anything drifted.
    readonly property string desktopState: !statusReady ? "loading"
        : installedIds.length === 0 ? "none"
        : driftIds.length > 0 ? "drift"
        : installedIds.length < userIds.length ? "partial" : "all"
    readonly property string terminalState: !termReady ? "loading"
        : term.error ? "error"
        : term.compatible === false ? "unsupported"
        : term.installed ? ((term.managed || []).some(m => m.state === "edited" || m.state === "missing") ? "changed"
                            : term.update_available ? "update" : "installed")
        : term.checkout ? "available" : "missing"

    function desktopText() {
        switch (desktopState) {
        case "loading": return qsTr("Checking…")
        case "none": return qsTr("Not installed")
        case "drift": return qsTr("Installed; %n component(s) changed since then", "", driftIds.length)
        case "partial": return qsTr("%1 of %2 components installed").arg(installedIds.length).arg(userIds.length)
        default: return qsTr("Installed and verified (%n component(s))", "", installedIds.length)
        }
    }
    function terminalText() {
        switch (terminalState) {
        case "loading": return qsTr("Checking…")
        case "error": return qsTr("Status unavailable")
        case "unsupported": return qsTr("Version %1 is not supported by this app").arg(term.installed_version || term.checkout.version)
        case "changed": return qsTr("Installed (%1); some of its files were changed").arg(term.installed_version)
        case "update": return qsTr("Installed (%1); version %2 is available").arg(term.installed_version).arg(term.checkout.version)
        case "installed": return qsTr("Installed (%1)").arg(term.installed_version)
        case "available": return qsTr("Not installed (version %1 is available)").arg(term.checkout.version)
        default: return qsTr("Not installed (optional)")
        }
    }
    function stateIcon(s) {
        return ({ "all": "emblem-ok-symbolic", "installed": "emblem-ok-symbolic", "drift": "emblem-warning",
                  "changed": "emblem-warning", "unsupported": "emblem-warning", "error": "emblem-error",
                  "update": "update-none", "partial": "emblem-information", "available": "emblem-information" })[s]
               || "emblem-information"
    }

    // One recommended next step, most important first.
    readonly property var next: {
        if (interrupted.length > 0)
            return { type: Kirigami.MessageType.Error, act: "recover", label: qsTr("Recover…"),
                     text: qsTr("An installation or restore was interrupted. Recover it before making other changes.") }
        if (busyElsewhere)
            return { type: Kirigami.MessageType.Warning, act: "", label: "",
                     text: qsTr("sako-theme is running elsewhere (for example in a terminal). Changes are locked until it ends.") }
        if (desktopState === "drift")
            return { type: Kirigami.MessageType.Warning, act: "review-drift", label: qsTr("Review…"),
                     text: qsTr("Some desktop settings were changed after installation (%1). Re-apply them, or keep your changes.")
                           .arg(driftIds.join(", ")) }
        if (desktopState === "none")
            return { type: Kirigami.MessageType.Information, act: "complete", label: qsTr("Get started…"),
                     text: qsTr("SAKO is not installed yet. Start with the complete experience or pick what you want below.") }
        if (desktopState === "partial")
            return { type: Kirigami.MessageType.Information, act: "desktop", label: qsTr("Review…"),
                     text: qsTr("%n desktop component(s) are not installed yet.", "", userIds.length - installedIds.length) }
        if (failCount > 0)
            return { type: Kirigami.MessageType.Warning, act: "diagnostics", label: qsTr("Details"),
                     text: qsTr("Diagnostics found %n problem(s).", "", failCount) }
        if (terminalState === "available" || terminalState === "update" || terminalState === "changed")
            return { type: Kirigami.MessageType.Information, act: "terminal", label: qsTr("Open"),
                     text: terminalState === "available" ? qsTr("The desktop theme is installed. SAKO Terminal Theme is available too.")
                           : terminalState === "update" ? qsTr("A newer SAKO Terminal Theme is available.")
                           : qsTr("Files of SAKO Terminal Theme were changed since it was installed.") }
        if (desktopState === "all")
            return { type: Kirigami.MessageType.Positive, act: "", label: "",
                     text: qsTr("Everything is installed and verified.") }
        return null
    }
    function run(act) {
        var w = applicationWindow()
        if (act === "recover") recoverDialog.open()
        else if (act === "review-drift") w.navigate("components", "review:" + driftIds.join(","))
        else if (act === "complete") w.navigate("components", "mode:complete")
        else if (act === "desktop") w.navigate("components", "mode:desktop")
        else if (act === "custom") w.navigate("components", "mode:custom")
        else if (act === "terminal") w.show("terminal")
        else if (act === "diagnostics") w.show("diagnostics")
    }

    actions: [
        Kirigami.Action {
            text: qsTr("Refresh")
            icon.name: "view-refresh"
            enabled: !page.backend.loading
            onTriggered: page.backend.refresh()
        }
    ]

    Kirigami.PromptDialog {
        id: recoverDialog
        title: qsTr("Recover interrupted transactions?")
        subtitle: qsTr("Restores the settings saved before %1. Settings you changed since then are left as they are.")
                  .arg(page.interrupted.join(", "))
        standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
        onAccepted: page.backend.recover()
    }

    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing

        RowLayout {
            spacing: Kirigami.Units.largeSpacing
            Layout.topMargin: Kirigami.Units.largeSpacing
            Kirigami.Icon {
                source: page.backend.iconUrl || "sako-theme-manager"
                fallback: "preferences-desktop-theme-global"
                implicitWidth: Kirigami.Units.iconSizes.large
                implicitHeight: implicitWidth
                Accessible.ignored: true
            }
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Kirigami.Heading { text: page.backend.about.project || "SAKO OS Theme"; level: 1; Layout.fillWidth: true; wrapMode: Text.Wrap }
                QQC2.Label {
                    textFormat: Text.PlainText
                    text: page.backend.about.slogan || ""
                    color: applicationWindow().secondaryTextColor
                }
            }
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.next !== null
            type: page.next ? page.next.type : Kirigami.MessageType.Information
            text: page.next ? page.next.text : ""
            actions: [
                Kirigami.Action {
                    text: page.next ? page.next.label : ""
                    visible: page.next !== null && page.next.act !== ""
                    enabled: page.next !== null && (!page.backend.busy || page.next.act === "diagnostics"
                                                     || page.next.act === "terminal")
                    onTriggered: page.run(page.next.act)
                }
            ]
        }

        // ------------------------------------------------------------ status
        Kirigami.ListSectionHeader { Layout.fillWidth: true; text: qsTr("Status") }

        StatusRow {
            iconName: "preferences-desktop-theme-global"
            title: qsTr("Desktop Theme")
            subtitle: page.desktopText()
            stateIcon: page.stateIcon(page.desktopState)
            buttonText: page.desktopState === "none" ? qsTr("Install…") : qsTr("Manage")
            onActivated: page.desktopState === "none" ? page.run("desktop") : applicationWindow().show("components")
        }
        StatusRow {
            iconName: "utilities-terminal"
            title: qsTr("Terminal Theme")
            subtitle: page.terminalText()
            stateIcon: page.stateIcon(page.terminalState)
            buttonText: qsTr("Open")
            onActivated: applicationWindow().show("terminal")
        }
        StatusRow {
            iconName: "tools-report-bug"
            title: qsTr("Compatibility")
            subtitle: page.checks.length === 0 ? qsTr("Checking…")
                      : page.failCount > 0 ? qsTr("%n problem(s) found", "", page.failCount)
                      : page.warnCount > 0 ? qsTr("Supported, %n warning(s)", "", page.warnCount)
                      : qsTr("Supported system, all checks pass")
            stateIcon: page.failCount > 0 ? "emblem-error" : page.warnCount > 0 ? "emblem-warning" : "emblem-ok-symbolic"
            buttonText: qsTr("Details")
            onActivated: applicationWindow().show("diagnostics")
        }
        StatusRow {
            iconName: "document-revert"
            title: qsTr("Last change")
            readonly property var last: (page.backend.backups || []).length
                                        ? page.backend.backups[page.backend.backups.length - 1] : null
            subtitle: !last ? qsTr("None yet")
                      : qsTr("%1 · %2").arg(last.created ? last.created.replace("T", " ").slice(0, 16) : last.id)
                                       .arg(last.components.join(", "))
            stateIcon: ""
            buttonText: qsTr("Backups")
            onActivated: applicationWindow().show("backups")
        }

        // ------------------------------------------------------ ways to start
        Kirigami.ListSectionHeader { Layout.fillWidth: true; text: qsTr("Install") }

        Repeater {
            model: [
                ["complete", "preferences-desktop-theme-global", qsTr("Complete SAKO experience"),
                 qsTr("Desktop theme now, then the terminal theme as a separate second step.")],
                ["desktop", "preferences-desktop-color", qsTr("Desktop theme only"),
                 qsTr("Colours, wallpaper, cursor, font, splash and lock screen for KDE Plasma.")],
                ["terminal", "utilities-terminal", qsTr("Terminal theme only"),
                 qsTr("Fish + Starship prompt and terminal colours (separate project).")],
                ["custom", "configure", qsTr("Custom"),
                 qsTr("Choose individual desktop components.")]
            ]
            delegate: QQC2.ItemDelegate {
                id: opt
                required property var modelData
                Layout.fillWidth: true
                enabled: !page.backend.busy || modelData[0] === "terminal"
                onClicked: page.run(modelData[0])
                Accessible.name: modelData[2]
                Accessible.description: modelData[3]
                contentItem: RowLayout {
                    spacing: Kirigami.Units.largeSpacing
                    Kirigami.Icon {
                        source: opt.modelData[1]
                        implicitWidth: Kirigami.Units.iconSizes.medium
                        implicitHeight: implicitWidth
                        Accessible.ignored: true
                    }
                    ColumnLayout {
                        spacing: 0
                        Layout.fillWidth: true
                        QQC2.Label { textFormat: Text.PlainText; text: opt.modelData[2]; font.weight: Font.DemiBold; Layout.fillWidth: true; wrapMode: Text.Wrap }
                        QQC2.Label {
                            textFormat: Text.PlainText
                            text: opt.modelData[3]
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                            color: applicationWindow().secondaryTextColor
                        }
                    }
                    Kirigami.Icon {
                        source: opt.mirrored ? "go-previous" : "go-next"
                        implicitWidth: Kirigami.Units.iconSizes.small
                        implicitHeight: implicitWidth
                        Accessible.ignored: true
                    }
                }
            }
        }
        QQC2.Label {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            Layout.leftMargin: Kirigami.Units.largeSpacing
            Layout.rightMargin: Kirigami.Units.largeSpacing
            wrapMode: Text.Wrap
            color: applicationWindow().secondaryTextColor
            text: qsTr("Nothing changes until you review a plan and confirm it. Every change is backed up first and can be undone in Backups. Boot screen and login screen are system components and are never installed from here.")
        }

        // ------------------------------------------------- technical detail
        Disclosure {
            title: qsTr("Current appearance settings")
            KeyValueList {
                rows: (page.backend.audit.settings || []).map(s => ({
                    label: s.area,
                    value: s.value == null ? qsTr("(KDE default)") : s.value,
                    chip: s.sako.length > 0 ? "SAKO" : "",
                    chipHint: qsTr("set by SAKO component %1").arg(s.sako.join(", "))
                }))
            }
        }
    }
}
