// SPDX-License-Identifier: AGPL-3.0-or-later
// SAKO Theme Manager main window. Pages only show data from the backend,
// which runs `sako-theme --json`; nothing here changes the system directly.

import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ApplicationWindow {
    id: root

    required property QtObject backend
    property string currentPage: ""
    property string lastError: ""
    property string lastErrorKind: "error"
    // Set by the installation mode on the Components page: the review then
    // lists the terminal theme as a second, separate step.
    property bool includeTerminal: false

    title: "SAKO Theme Manager"
    width: Kirigami.Units.gridUnit * 56
    height: Kirigami.Units.gridUnit * 38
    minimumWidth: Kirigami.Units.gridUnit * 20
    minimumHeight: Kirigami.Units.gridUnit * 20

    // WCAG 2.2 AA: secondary text must still reach 4.5:1. Breeze Light's
    // inactive text measures 3.7:1, so there the normal text colour is used.
    function luminance(c) {
        function ch(x) { return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4) }
        return 0.2126 * ch(c.r) + 0.7152 * ch(c.g) + 0.0722 * ch(c.b)
    }
    function contrast(a, b) {
        var x = luminance(a), y = luminance(b)
        return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
    }
    readonly property color secondaryTextColor: {
        var dim = Kirigami.Theme.disabledTextColor
        var ok = contrast(dim, Kirigami.Theme.backgroundColor) >= 4.5
                 && contrast(dim, viewTheme.Kirigami.Theme.backgroundColor) >= 4.5
        return ok ? dim : Kirigami.Theme.textColor
    }
    Item {
        id: viewTheme
        Kirigami.Theme.colorSet: Kirigami.Theme.View
        Kirigami.Theme.inherit: false
    }

    readonly property var pages: ({
        "overview": "OverviewPage.qml",
        "components": "ComponentsPage.qml",
        "terminal": "TerminalPage.qml",
        "backups": "BackupsPage.qml",
        "diagnostics": "DiagnosticsPage.qml",
        "about": "AboutPage.qml"
    })

    function show(name) {
        if (name === currentPage && pageStack.depth > 0) {
            while (pageStack.depth > 1)
                pageStack.pop()
            return
        }
        currentPage = name
        pageStack.clear()
        pageStack.push(Qt.resolvedUrl(pages[name]), { backend: root.backend })
    }

    // Opens a page (file name) to the right of `from`: two columns on a wide
    // window, one after the other on a narrow one.
    function pushAfter(from, file) {
        while (pageStack.depth > 0 && pageStack.lastItem !== from)
            pageStack.pop()
        pageStack.push(Qt.resolvedUrl(file), { backend: root.backend })
    }

    // Deep link used by `sako-theme-manager --page …` and tools/preview_gui.py:
    // page name, then optionally "preview:<id>", "review:<id,id>", "restore:<tx>",
    // "terminal" or "mode:<complete|desktop|terminal|custom>".
    function navigate(name, open) {
        if (open === "mode:terminal") {
            // Terminal theme only: its own page (separate project).
            includeTerminal = true
            show("terminal")
            return
        }
        show(name)
        if (!open)
            return
        var kind = open.split(":")[0], arg = open.slice(kind.length + 1)
        var p = pageStack.lastItem
        if (kind === "preview" && p.openPreview) p.openPreview(arg)
        else if (kind === "review" && p.openReview) {
            for (var id of arg.split(",")) p.setSelected(id, true)
            p.openReview()
        } else if (kind === "restore" && p.openRestore) p.openRestore(arg)
        else if (kind === "terminal") show("terminal")
        else if (kind === "mode" && p.setMode) p.setMode(arg)
    }

    function tell(kind, text) {
        if (kind === "error" || kind === "warning") {
            lastErrorKind = kind
            lastError = text
        } else {
            showPassiveNotification(text)
        }
    }

    Connections {
        target: root.backend
        function onMessage(kind, text) { root.tell(kind, text) }
    }

    // Closing the window would end the running sako-theme process half-way
    // (an interrupted transaction). Keep the window until the run finishes.
    onClosing: (close) => {
        if (backend.activity !== "") {
            close.accepted = false
            tell("warning", qsTr("Please wait: %1 is still running. The window can be closed when it finishes.")
                            .arg(backend.activity.toLowerCase()))
        }
    }

    header: ColumnLayout {
        spacing: 0
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: root.backend.activity !== ""
            type: Kirigami.MessageType.Information
            icon.name: "run-build"
            // An honest state, not a progress bar: the engine reports the
            // result when it is done (usually within seconds).
            text: root.backend.activity + "… sako-theme is running. Other changes are locked until it finishes."
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: root.lastError !== ""
            type: root.lastErrorKind === "error" ? Kirigami.MessageType.Error : Kirigami.MessageType.Warning
            text: root.lastError
            showCloseButton: true
            onVisibleChanged: if (!visible) root.lastError = ""
        }
    }

    globalDrawer: Kirigami.GlobalDrawer {
        id: drawer
        isMenu: false
        modal: !root.wideScreen
        handleVisible: modal
        collapsible: true
        showHeaderWhenCollapsed: true
        header: Kirigami.AbstractApplicationHeader {
            contentItem: RowLayout {
                anchors.fill: parent
                anchors.margins: Kirigami.Units.smallSpacing
                Kirigami.Icon {
                    source: root.backend.iconUrl || "sako-theme-manager"
                    fallback: "preferences-desktop-theme-global"
                    implicitWidth: Kirigami.Units.iconSizes.medium
                    implicitHeight: implicitWidth
                }
                Kirigami.Heading {
                    level: 4
                    text: "SAKO"
                    visible: !drawer.collapsed
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
            }
        }
        // Six places, in the order a new user needs them. Installing is
        // started from Overview or Desktop Theme; Terminal Theme is its own
        // page because it is a separate project with its own installer.
        actions: [
            Kirigami.Action {
                text: qsTr("Overview")
                icon.name: "go-home"
                shortcut: "Ctrl+1"
                checkable: true
                checked: root.currentPage === "overview"
                onTriggered: root.show("overview")
            },
            Kirigami.Action {
                text: qsTr("Desktop Theme")
                icon.name: "preferences-desktop-theme-global"
                shortcut: "Ctrl+2"
                checkable: true
                checked: root.currentPage === "components"
                onTriggered: root.show("components")
            },
            Kirigami.Action {
                text: qsTr("Terminal Theme")
                icon.name: "utilities-terminal"
                shortcut: "Ctrl+3"
                checkable: true
                checked: root.currentPage === "terminal"
                onTriggered: root.show("terminal")
            },
            Kirigami.Action {
                text: qsTr("Backups")
                icon.name: "document-revert"
                shortcut: "Ctrl+4"
                checkable: true
                checked: root.currentPage === "backups"
                onTriggered: root.show("backups")
            },
            Kirigami.Action {
                text: qsTr("Diagnostics")
                icon.name: "tools-report-bug"
                shortcut: "Ctrl+5"
                checkable: true
                checked: root.currentPage === "diagnostics"
                onTriggered: root.show("diagnostics")
            },
            Kirigami.Action {
                text: qsTr("About")
                icon.name: "help-about"
                shortcut: "Ctrl+6"
                checkable: true
                checked: root.currentPage === "about"
                onTriggered: root.show("about")
            }
        ]
    }

    Shortcut {
        sequences: [StandardKey.Refresh, "Ctrl+R"]
        onActivated: root.backend.refresh()
    }


    Component.onCompleted: show("overview")
    pageStack.defaultColumnWidth: Kirigami.Units.gridUnit * 24
}
