// One translated word. Decides IN_PLACE vs ABOVE_LINE from real text metrics:
//   single word that fits (or fits condensed to minScale) -> drawn over the word on a
//   background-coloured plate; otherwise a label above the line (below if no room).
import QtQuick

Item {
  id: t
  required property var model
  required property int index
  property real screenX: 0
  property real screenY: 0
  property real screenW: 1920
  property real screenH: 1080
  signal finished(int tid)

  anchors.fill: parent

  // word box, monitor-local
  readonly property real wx: model.wx - screenX
  readonly property real wy: model.wy - screenY
  readonly property real ww: model.ww
  readonly property real wh: model.wh

  readonly property bool single: model.label.indexOf(" ") < 0
  readonly property real textW: metrics.advanceWidth
  readonly property real spaceW: model.spaceAfter ? space.advanceWidth : 0
  // English may run into the following space but keeps most of it, so words never touch
  readonly property real avail: ww + spaceW * 0.2
  readonly property string mode: {
    if (!single) return "above"
    if (textW <= avail) return "in_place"
    if (textW * model.minScale <= avail) return "in_place"
    return model.wide === "overflow" ? "in_place" : "above"
  }
  readonly property real xScale: mode !== "in_place" || textW <= avail ? 1
                                 : Math.max(model.minScale, avail / textW)
  readonly property real lineH: Math.max(wh, fm.height)
  // Label above the line, or below it when it would leave the monitor.
  readonly property bool below: wy - fm.height - 1 < 0
  readonly property real labelW: textW + 12
  readonly property real labelX: Math.max(2, Math.min(screenW - 2 - labelW, wx + ww / 2 - labelW / 2))
  readonly property real labelY: below ? wy + wh + 1 : wy - fm.height - 1

  FontMetrics { id: fm; font: txt.font }
  TextMetrics { id: metrics; font: txt.font; text: t.model.label }
  TextMetrics { id: space; font: txt.font; text: " " }

  opacity: 0
  property real lift: t.mode === "above" ? 2 : 0

  Component.onCompleted: {
    if (model.fadeIn > 0) fadeIn.start(); else { opacity = 1; lift = 0 }
  }
  ParallelAnimation {
    id: fadeIn
    NumberAnimation { target: t; property: "opacity"; to: 1; duration: t.model.fadeIn; easing.type: Easing.OutCubic }
    NumberAnimation { target: t; property: "lift"; to: 0; duration: t.model.fadeIn; easing.type: Easing.OutCubic }
  }
  Connections {
    target: t.model
    function onDyingChanged() { if (t.model.dying) { fadeIn.stop(); fadeOut.start() } }
  }
  SequentialAnimation {
    id: fadeOut
    NumberAnimation { target: t; property: "opacity"; to: 0; duration: t.model.fadeOut; easing.type: Easing.InCubic }
    ScriptAction { script: t.finished(t.model.tid) }
  }

  // ---- IN_PLACE: plate hides the Serbian word, English sits on its baseline ----
  Rectangle {
    visible: t.mode === "in_place"
    // 1.5 px margin: app antialiasing bleeds slightly past the glyph boxes
    x: t.wx - 1.5
    y: t.wy
    // never reach the next word's first glyph
    width: Math.min(Math.max(t.ww, t.textW * t.xScale) + 3, t.ww + 1.5 + Math.max(0, t.spaceW - 1.5))
    height: t.wh
    color: t.model.bg
    antialiasing: false
  }

  // ---- ABOVE_LINE: underline ties the label to the word ----
  Rectangle {
    visible: t.mode === "above" && t.model.underline
    x: t.wx
    y: t.wy + t.wh - 1
    width: t.ww
    height: 1
    color: t.model.fg
    opacity: 0.45
  }
  Rectangle {
    visible: t.mode === "above"
    x: t.labelX
    y: t.labelY + t.lift
    width: t.labelW
    height: fm.height
    radius: 2
    color: t.model.bg
  }

  Text {
    id: txt
    text: t.model.label
    color: t.model.fg
    font.family: t.model.family
    font.pixelSize: t.model.px
    font.weight: t.model.weight
    font.italic: t.model.italic
    renderType: Text.NativeRendering
    textFormat: Text.PlainText
    x: t.mode === "above" ? t.labelX + 6 : t.wx
    // vertically centre the font's box in the word's line box: same baseline as the app
    y: t.mode === "above" ? t.labelY + t.lift : t.wy + (t.wh - fm.height) / 2
    transform: Scale { xScale: t.xScale; origin.x: 0 }
  }
}
