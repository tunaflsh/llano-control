import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk
from llano_control.gui import App, disable_scroll, responsive_mode


class ResponsiveLayoutTests(unittest.TestCase):
    def test_breakpoints_across_wide_tiled_and_narrow_widths(self):
        self.assertEqual(responsive_mode(1100), {
            'stacked': False, 'compact_header': False, 'compact_footer': False, 'hide_picture': False,
        })
        self.assertEqual(responsive_mode(715), {
            'stacked': True, 'compact_header': False, 'compact_footer': False, 'hide_picture': False,
        })
        self.assertEqual(responsive_mode(580), {
            'stacked': True, 'compact_header': True, 'compact_footer': False, 'hide_picture': False,
        })
        self.assertEqual(responsive_mode(440), {
            'stacked': True, 'compact_header': True, 'compact_footer': True, 'hide_picture': True,
        })

    def test_apply_responsive_layout_toggles_orientations_and_deduplicates(self):
        app = SimpleNamespace(
            closed=False, layout_state=None,
            columns=Mock(), top=Mock(), action_row=Mock(),
            hero_picture=Mock(), outer=Mock(), root=Mock(),
            margins=Mock(),
        )
        App.apply_responsive_layout(app, 715)
        app.columns.set_orientation.assert_called_once_with(Gtk.Orientation.VERTICAL)
        app.top.set_orientation.assert_called_once_with(Gtk.Orientation.HORIZONTAL)
        app.action_row.set_orientation.assert_called_once_with(Gtk.Orientation.HORIZONTAL)
        app.hero_picture.set_visible.assert_called_once_with(True)
        app.root.add_css_class.assert_called_once_with('compact')

        # Repeating a width in the same breakpoint band is a no-op.
        App.apply_responsive_layout(app, 720)
        app.columns.set_orientation.assert_called_once()

        # Expanding back to wide restores horizontal columns and clears compact styling.
        App.apply_responsive_layout(app, 1040)
        self.assertEqual(app.columns.set_orientation.call_args.args[0], Gtk.Orientation.HORIZONTAL)
        app.root.remove_css_class.assert_called_once_with('compact')

    def test_surface_layout_ignores_unchanged_width(self):
        app = SimpleNamespace(apply_responsive_layout=Mock())
        with patch('llano_control.gui.GLib.idle_add') as idle:
            App.on_surface_layout(app, None, 715, 804)
            App.on_surface_layout(app, None, 715, 804)
            App.on_surface_layout(app, None, 1040, 804)
        self.assertEqual(idle.call_count, 2)

    def test_disable_scroll_only_disables_scroll_controllers(self):
        scroll_ctrl = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        key_ctrl = Gtk.EventControllerKey.new()
        widget = Mock()
        widget.observe_controllers.return_value = [scroll_ctrl, key_ctrl]
        self.assertIs(disable_scroll(widget), widget)
        self.assertEqual(scroll_ctrl.get_propagation_phase(), Gtk.PropagationPhase.NONE)
        self.assertNotEqual(key_ctrl.get_propagation_phase(), Gtk.PropagationPhase.NONE)


if __name__ == '__main__':
    unittest.main()
