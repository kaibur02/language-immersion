#!/usr/bin/env python3
"""GTK4 calibration/test window: Serbian text + a 6x6 magenta marker at the label's top-left.

`immersion calibrate` launches it, reads the label's AT-SPI extents and finds the marker
on screen to compute the per-toolkit offset. Also handy for manual desktop testing.
"""
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

TEXT = ("KALIBRACIJA Juče sam pisao pismo prijatelju. Kuća je velika i lepa.\n"
        "Deca se igraju u parku, a ljudi rade mnogo. Pisaću ti sutra.")

CSS = b"""
window { background: #f6f4ef; }
label.probe { font-size: 15pt; color: #222222; }
.marker { background: #ff00ff; min-width: 6px; min-height: 6px; }
"""


class Probe(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="io.immersion.Gtk4Probe")

    def do_activate(self):
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gtk.Widget.get_display(Gtk.Window()), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win = Gtk.ApplicationWindow(application=self, title="Immersion GTK4 probe")
        win.set_default_size(820, 220)
        overlay = Gtk.Overlay()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.set_margin_start(40)
        box.set_margin_top(40)
        label = Gtk.Label(label=sys.argv[1] if len(sys.argv) > 1 else TEXT)
        label.add_css_class("probe")
        label.set_xalign(0)
        label.set_halign(Gtk.Align.START)
        label.set_valign(Gtk.Align.START)
        box.append(label)
        overlay.set_child(box)
        marker = Gtk.Box()
        marker.add_css_class("marker")
        marker.set_halign(Gtk.Align.START)
        marker.set_valign(Gtk.Align.START)
        marker.set_margin_start(40 - 8)
        marker.set_margin_top(40 - 8)
        overlay.add_overlay(marker)
        win.set_child(overlay)
        win.present()


if __name__ == "__main__":
    Probe().run([sys.argv[0]])
