// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ScrollablePage {
    id: page
    required property QtObject backend
    title: qsTr("Diagnostics")

    readonly property var checks: backend.doctor.checks || []
    readonly property var det: backend.detect || ({})

    function levelIcon(level) {
        return ({ "ok": "emblem-ok-symbolic", "warn": "emblem-warning", "fail": "emblem-error",
                  "info": "emblem-information" })[level] || "emblem-information"
    }
    function levelText(level) {
        return ({ "ok": qsTr("OK"), "warn": qsTr("Warning"), "fail": qsTr("Problem"), "info": qsTr("Info") })[level] || level
    }

    actions: [
        Kirigami.Action {
            text: qsTr("Check again")
            icon.name: "view-refresh"
            enabled: !page.backend.loading
            onTriggered: page.backend.refresh()
        },
        Kirigami.Action {
            text: qsTr("Copy report")
            icon.name: "edit-copy"
            enabled: page.checks.length > 0
            onTriggered: page.backend.copyReport()
        }
    ]

    ColumnLayout {
        spacing: 0

        Kirigami.ListSectionHeader { Layout.fillWidth: true; text: qsTr("Checks (read-only)") }

        Kirigami.PlaceholderMessage {
            Layout.fillWidth: true
            visible: page.checks.length === 0
            text: qsTr("Running checks…")
        }

        Repeater {
            model: page.checks
            delegate: RowLayout {
                required property var modelData
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.smallSpacing
                Layout.leftMargin: Kirigami.Units.largeSpacing
                spacing: Kirigami.Units.largeSpacing
                Kirigami.Icon {
                    source: page.levelIcon(modelData.level)
                    implicitWidth: Kirigami.Units.iconSizes.smallMedium
                    implicitHeight: implicitWidth
                    Layout.alignment: Qt.AlignTop
                    Accessible.name: page.levelText(modelData.level)
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    QQC2.Label {
                        textFormat: Text.PlainText
                        text: page.levelText(modelData.level) + " · " + modelData.id
                        font.weight: Font.DemiBold
                    }
                    QQC2.Label {
                        textFormat: Text.PlainText
                        text: modelData.detail
                        wrapMode: Text.WrapAnywhere
                        Layout.fillWidth: true
                    }
                    QQC2.Label {
                        textFormat: Text.PlainText
                        visible: !!modelData.hint && modelData.level !== "ok"
                        text: modelData.hint || ""
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                        color: applicationWindow().secondaryTextColor
                    }
                }
            }
        }

        Kirigami.FormLayout {
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.largeSpacing
            Kirigami.Separator { Kirigami.FormData.isSection: true; Kirigami.FormData.label: qsTr("Platform") }
            QQC2.Label { textFormat: Text.PlainText; Kirigami.FormData.label: qsTr("Desktop:"); text: (page.det.desktop || "?") + ", " + (page.det.session_type || "?") }
            QQC2.Label { textFormat: Text.PlainText; Kirigami.FormData.label: qsTr("Plasma:"); text: page.det.plasma || qsTr("unknown") }
            QQC2.Label { textFormat: Text.PlainText; Kirigami.FormData.label: qsTr("Login manager:"); text: page.det.display_manager || qsTr("unknown") }
            QQC2.Label { textFormat: Text.PlainText; Kirigami.FormData.label: qsTr("Boot loader:"); text: page.det.bootloader || qsTr("unknown") }
            QQC2.Label { textFormat: Text.PlainText; Kirigami.FormData.label: qsTr("Boot splash:"); text: page.det.plymouth_theme || qsTr("unknown") }
            QQC2.Label {
                textFormat: Text.PlainText
                Kirigami.FormData.label: qsTr("Terminal theme:")
                text: page.det.sako_terminal_theme ? qsTr("SAKO Terminal Theme found") : qsTr("not found")
            }
            QQC2.Label {
                textFormat: Text.PlainText
                Kirigami.FormData.label: qsTr("This app:")
                readonly property var a: page.backend.about || ({})
                text: a.mode === "development" ? qsTr("%1, development copy").arg(a.version)
                      : a.mode ? qsTr("%1, installed").arg(a.version) : ""
            }
        }

        Disclosure {
            Layout.margins: Kirigami.Units.smallSpacing
            title: qsTr("Current appearance settings")
            KeyValueList {
                stacked: true
                rows: (page.backend.audit.settings || []).map(s => ({
                    label: s.area + " (" + s.file + ")",
                    value: s.value == null ? qsTr("(KDE default)") : s.value,
                    chip: s.sako.length > 0 ? "SAKO" : ""
                }))
            }
        }
    }
}
