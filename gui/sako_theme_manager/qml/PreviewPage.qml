// SPDX-License-Identifier: AGPL-3.0-or-later
// What a component looks like, from its real build output (`preview --json`):
// colour swatches parsed from the built .colors file, built images and the
// built splash QML rendered at a reduced scale. Nothing is installed.
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ScrollablePage {
    id: page
    required property QtObject backend
    readonly property var pv: backend.preview || ({})
    readonly property bool ready: pv.id !== undefined && !pv.error
    title: ready ? pv.name : qsTr("Preview")

    // Prefer the smallest raster (the preview is small; a 5K image would
    // only cost memory). Labels look like "1920x1080.jpg".
    function smallest(images) {
        var best = null, bestPx = 0
        for (var img of images || []) {
            var m = /^(\d+)x(\d+)/.exec(img.label)
            var px = m ? m[1] * m[2] : 1e12
            if (best === null || px < bestPx) { best = img; bestPx = px }
        }
        return best
    }
    readonly property var mainImage: ready ? smallest(pv.images.filter(i => !i.path.endsWith(".svg"))) : null
    readonly property var svgImages: ready ? pv.images.filter(i => i.path.endsWith(".svg")) : []

    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing

        Kirigami.PlaceholderMessage {
            Layout.fillWidth: true
            visible: !page.ready && !page.pv.error
            text: qsTr("Building the preview…")
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: page.pv.error !== undefined
            type: Kirigami.MessageType.Error
            text: page.pv.error || ""
        }

        QQC2.Label {
            textFormat: Text.PlainText
            visible: page.ready
            text: page.pv.description || ""
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        // Colour schemes
        Repeater {
            model: page.ready ? page.pv.swatches : []
            delegate: ColumnLayout {
                required property var modelData
                Layout.fillWidth: true
                Kirigami.Heading { level: 3; text: modelData.scheme }
                Flow {
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.largeSpacing
                    Repeater {
                        model: modelData.colors
                        delegate: RowLayout {
                            required property var modelData
                            width: Kirigami.Units.gridUnit * 9
                            Rectangle {
                                implicitWidth: Kirigami.Units.gridUnit * 2
                                implicitHeight: implicitWidth
                                radius: Kirigami.Units.cornerRadius
                                color: modelData.hex
                                border.color: Kirigami.Theme.textColor
                                border.width: 1
                                Accessible.role: Accessible.Graphic
                                Accessible.name: modelData.role + " " + modelData.hex
                            }
                            ColumnLayout {
                                spacing: 0
                                QQC2.Label { textFormat: Text.PlainText; text: modelData.role }
                                QQC2.Label {
                                    textFormat: Text.PlainText
                                    text: modelData.hex
                                    font.family: "monospace"
                                    color: applicationWindow().secondaryTextColor
                                }
                            }
                        }
                    }
                }
            }
        }

        // Built splash QML, scaled down from a 16:10 screen.
        Repeater {
            model: page.ready ? page.pv.qml : []
            delegate: Item {
                id: frame
                required property string modelData   // file URL (backend checked it is in build/)
                Layout.fillWidth: true
                Layout.preferredHeight: width * 10 / 16
                clip: true
                Accessible.role: Accessible.Graphic
                Accessible.name: qsTr("Preview of the splash screen")
                Loader {
                    id: splash
                    width: 1600
                    height: 1000
                    scale: frame.width / 1600
                    transformOrigin: Item.TopLeft
                    source: frame.modelData
                    asynchronous: true
                    onLoaded: if (item.stage !== undefined) item.stage = 4
                }
                QQC2.Label {
                    textFormat: Text.PlainText
                    anchors.centerIn: parent
                    visible: splash.status === Loader.Error
                    text: qsTr("The splash preview could not be rendered.")
                }
            }
        }

        Image {
            visible: page.mainImage !== null && page.pv.qml.length === 0
            Layout.fillWidth: true
            Layout.preferredHeight: width * (implicitHeight > 0 ? implicitHeight / implicitWidth : 10 / 16)
            source: page.mainImage ? page.mainImage.url : ""
            sourceSize.width: 960
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            Accessible.role: Accessible.Graphic
            Accessible.name: qsTr("Preview image %1").arg(page.mainImage ? page.mainImage.label : "")
        }
        QQC2.Label {
            textFormat: Text.PlainText
            visible: page.ready && page.pv.images.length > 1 && page.pv.qml.length === 0
            text: qsTr("Sizes in the package: %1").arg(page.ready ? page.pv.images.map(i => i.label.replace(/\.\w+$/, "")).join(", ") : "")
            wrapMode: Text.Wrap
            Layout.fillWidth: true
            color: applicationWindow().secondaryTextColor
        }

        // Dependencies (e.g. the lock screen uses the wallpaper package).
        Repeater {
            model: page.ready ? Object.keys(page.pv.dependency_images) : []
            delegate: ColumnLayout {
                required property string modelData
                readonly property var img: page.smallest(page.pv.dependency_images[modelData].filter(i => !i.path.endsWith(".svg")))
                Layout.fillWidth: true
                visible: img !== null
                QQC2.Label { textFormat: Text.PlainText; text: qsTr("Uses the image from “%1”:").arg(modelData) }
                Image {
                    Layout.fillWidth: true
                    Layout.preferredHeight: width * 10 / 16
                    source: parent.img ? parent.img.url : ""
                    sourceSize.width: 960
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                    Accessible.name: qsTr("Preview image")
                }
            }
        }

        KeyValueList {
            title: qsTr("What installing it does")
            stacked: true
            rows: !page.ready ? [] : page.pv.settings.map(s => ({
                label: s.key,
                value: s.value == null ? qsTr("removed (KDE default)") : s.value
            })).concat(page.pv.actions.map(a => ({ label: qsTr("Runs"), value: a, mono: true })))
        }

        Repeater {
            model: page.ready ? page.pv.notes : []
            delegate: QQC2.Label {
                textFormat: Text.PlainText
                required property string modelData
                text: "• " + modelData
                wrapMode: Text.Wrap
                Layout.fillWidth: true
                color: applicationWindow().secondaryTextColor
            }
        }
    }
}
