// Language immersion overlay: draws English over Serbian words in desktop apps.
// One click-through, focus-less layer surface per monitor; all logic lives in the
// daemon. This process also receives the hold key (Hyprland global shortcut
// language-immersion:hold) and forwards it, so no process starts per key press.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Hyprland

ShellRoot {
  id: root

  ListModel { id: items }

  property bool held: false
  property double lastBeat: 0

  function send(obj) {
    if (!sock.connected) return
    obj.v = 1
    sock.write(JSON.stringify(obj) + "\n")
    sock.flush()
  }

  function indexOf(tid) {
    for (let i = 0; i < items.count; i++)
      if (items.get(i).tid === tid) return i
    return -1
  }

  function removeItem(tid) {
    const i = indexOf(tid)
    if (i >= 0) items.remove(i)
  }

  function onMessage(m) {
    switch (m.t) {
    case "show": {
      const f = m.font || {}
      const row = {
        tid: m.target_id, monitor: m.monitor || "",
        wx: m.word.x, wy: m.word.y, ww: m.word.w, wh: m.word.h,
        label: m.text, modeHint: m.mode_hint || "single",
        family: f.family || "sans-serif", px: f.px || 14, weight: f.weight || 400, italic: !!f.italic,
        fg: m.fg || "#000000", bg: m.bg || "#ffffff",
        fadeIn: m.fade_ms === undefined ? 160 : m.fade_ms,
        fadeOut: m.fade_out_ms === undefined ? 120 : m.fade_out_ms,
        wide: m.wide_single_word || "above", minScale: m.min_x_scale || 0.8,
        underline: m.underline !== false, spaceAfter: m.space_after !== false, dying: false
      }
      const i = indexOf(m.target_id)
      if (i >= 0) items.set(i, row); else items.append(row)
      lastBeat = Date.now()
      break
    }
    case "hide": {
      const i = indexOf(m.target_id)
      if (i < 0) break
      if (!m.fade_ms) items.remove(i)
      else { items.setProperty(i, "fadeOut", m.fade_ms); items.setProperty(i, "dying", true) }
      break
    }
    case "hide_all":
      items.clear()
      break
    case "heartbeat":
      lastBeat = Date.now()
      break
    case "welcome":
      root.send({ t: "hold", state: root.held ? "down" : "up", source: "overlay" })
      break
    }
  }

  Socket {
    id: sock
    path: (Quickshell.env("XDG_RUNTIME_DIR") || "/run/user/1000") + "/language-immersion/daemon.sock"
    connected: true
    onConnectedChanged: {
      if (connected) root.send({ t: "hello", role: "overlay", pid: 0, client_version: "overlay-1" })
      else items.clear()
    }
    parser: SplitParser {
      onRead: data => { try { root.onMessage(JSON.parse(data)) } catch (e) { console.warn("bad message", e) } }
    }
  }

  // Reconnect while the daemon restarts.
  Timer {
    interval: 1000; running: !sock.connected; repeat: true
    onTriggered: { sock.connected = false; sock.connected = true }
  }

  // Watchdog: the daemon sends heartbeats while anything is shown or held.
  Timer {
    interval: 100; repeat: true; running: items.count > 0
    onTriggered: if (Date.now() - root.lastBeat > 400) items.clear()
  }

  GlobalShortcut {
    appid: "language-immersion"
    name: "hold"
    description: "Hold to show English for the Serbian word under the pointer"
    onPressed: { root.held = true; root.send({ t: "hold", state: "down", source: "key" }) }
    onReleased: { root.held = false; root.send({ t: "hold", state: "up", source: "key" }); items.clear() }
  }

  Variants {
    model: Quickshell.screens
    delegate: PanelWindow {
      id: win
      required property var modelData
      screen: modelData
      anchors { top: true; bottom: true; left: true; right: true }
      color: "transparent"
      exclusionMode: ExclusionMode.Ignore
      WlrLayershell.layer: WlrLayer.Overlay
      WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
      WlrLayershell.namespace: "language-immersion"
      mask: Region {}
      // Nothing is drawn unless an item lives on this monitor.
      visible: true

      Repeater {
        model: items
        delegate: Translation {
          screenX: win.modelData.x
          screenY: win.modelData.y
          screenW: win.width
          screenH: win.height
          visible: model.monitor === win.modelData.name
          onFinished: tid => root.removeItem(tid)
        }
      }
    }
  }
}
