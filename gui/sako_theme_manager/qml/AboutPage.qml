// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ScrollablePage {
    id: page
    required property QtObject backend
    readonly property var a: backend.about || ({})
    title: qsTr("About")

    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing

        RowLayout {
            spacing: Kirigami.Units.largeSpacing
            Kirigami.Icon {
                source: page.backend.iconUrl || "sako-theme-manager"
                fallback: "preferences-desktop-theme-global"
                implicitWidth: Kirigami.Units.iconSizes.enormous
                implicitHeight: implicitWidth
                Accessible.ignored: true
            }
            ColumnLayout {
                spacing: 0
                Kirigami.Heading { text: page.a.name || "SAKO Theme Manager"; level: 1 }
                QQC2.Label { textFormat: Text.PlainText; text: qsTr("Version %1").arg(page.a.version || "?") }
                QQC2.Label { textFormat: Text.PlainText; text: page.a.slogan || ""; color: applicationWindow().secondaryTextColor }
            }
        }

        QQC2.Label {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: qsTr("Appearance manager for %1 on CachyOS and KDE Plasma 6. Every change is planned, confirmed, backed up and verified by the sako-theme engine; this window only shows and starts its commands.")
                  .arg(page.a.project || "SAKO OS Theme")
        }

        Kirigami.FormLayout {
            Layout.fillWidth: true
            QQC2.Label { textFormat: Text.PlainText; Kirigami.FormData.label: qsTr("Copyright:"); text: page.a.copyright || ""; wrapMode: Text.Wrap; Layout.maximumWidth: Kirigami.Units.gridUnit * 20 }
            QQC2.Label { textFormat: Text.PlainText; Kirigami.FormData.label: qsTr("Licence:"); text: page.a.license || ""; wrapMode: Text.Wrap; Layout.maximumWidth: Kirigami.Units.gridUnit * 20 }
            QQC2.Label {
                textFormat: Text.PlainText
                Kirigami.FormData.label: qsTr("Source code:")
                // A build that is not published has no link to open.
                text: page.a.homepage_published ? page.a.homepage : qsTr("not published yet")
            }
            QQC2.Label {
                textFormat: Text.PlainText
                Kirigami.FormData.label: qsTr("Installation:")
                text: page.a.mode === "development" ? qsTr("development copy (source checkout)")
                      : page.a.mode === "installed" ? qsTr("installed") : ""
            }
        }

        CommandRow {
            backend: page.backend
            isLink: true
            label: qsTr("Related project: SAKO Terminal Theme")
            command: page.a.terminal_repository || ""
        }

        Disclosure {
            title: qsTr("Technical details")
            KeyValueList {
                stacked: true
                rows: [
                    { label: qsTr("Engine interface"), value: qsTr("JSON contract v%1").arg(page.a.json_contract || "?") },
                    { label: qsTr("Python"), value: page.a.python || "" },
                    { label: qsTr("Program files"), value: page.a.data_dir || "", mono: true },
                    { label: qsTr("Generated previews"), value: page.a.build_dir || "", mono: true },
                    { label: qsTr("Documentation"), value: page.a.docs_dir || "", mono: true }
                ]
            }
        }

        Disclosure {
            title: qsTr("Artwork licences")
            QQC2.Label {
                textFormat: Text.PlainText
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: qsTr("Every artwork file has a recorded origin and licence. \"candidate\" means not yet approved for a public release.")
            }
            KeyValueList {
                stacked: true
                rows: (page.a.assets || []).map(x => ({ label: x.path, value: x.licence + " · " + x.status, mono: true }))
            }
        }

        Disclosure {
            title: qsTr("Component versions")
            KeyValueList {
                rows: page.a.components ? Object.keys(page.a.components).sort()
                                          .map(k => ({ label: k, value: page.a.components[k] })) : []
            }
        }
    }
}
