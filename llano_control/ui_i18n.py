"""Refresh presentation properties in place, without rebuilding editable widgets."""
import weakref
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import GObject, Gtk, Pango
from .i18n import t, source_text

_widgets = weakref.WeakSet()

def bind(widget, method, text):
    if not hasattr(widget, '_translations'):
        widget._translations = {}
    widget._translations[method] = source_text(text)
    _widgets.add(widget)
    getattr(widget, method)(t(source_text(text)))

def refresh():
    for widget in list(_widgets):
        for method, text in widget._translations.items():
            getattr(widget, method)(t(text))

class Label(Gtk.Label):
    def __init__(self, **kwargs):
        text = kwargs.pop('label', '')
        super().__init__(**kwargs)
        self.set_text(text)

    def set_text(self, text):
        self._remember('set_text', text)
        translated=t(source_text(text))
        if self.get_text()!=translated: Gtk.Label.set_text(self, translated)

    def set_tooltip_text(self, text):
        self._remember('set_tooltip_text', text)
        translated=t(source_text(text))
        if self.get_tooltip_text()!=translated: Gtk.Label.set_tooltip_text(self, translated)

    def _remember(self, method, text):
        if not hasattr(self, '_translations'): self._translations = {}
        source=source_text(text)
        if method in self._translations and self._translations[method]==source:return
        self._translations[method] = source
        _widgets.add(self)

def button(widget_type, **kwargs):
    text = kwargs.pop('label', None)
    widget = widget_type(**kwargs)
    if text is not None: bind(widget, 'set_label', text)
    return widget

class DropDown(Gtk.DropDown):
    __gsignals__ = {'changed': (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, translate=True):
        self._model = Gtk.StringList()
        super().__init__(model=self._model)
        self._translate = translate
        self._row_ids = []
        self._row_sources = []
        self._suppress = False
        self._last_id = None
        factory = Gtk.SignalListItemFactory()
        factory.connect('setup', lambda _, item: item.set_child(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)))
        factory.connect('bind', lambda _, item: item.get_child().set_text(item.get_item().get_string()))
        self.set_factory(factory)
        list_factory = Gtk.SignalListItemFactory()
        list_factory.connect('setup', lambda _, item: item.set_child(Gtk.Label(xalign=0)))
        list_factory.connect('bind', lambda _, item: item.get_child().set_text(item.get_item().get_string()))
        self.set_list_factory(list_factory)
        self.set_hexpand(True)
        self.connect('notify::selected', self._on_selected)
        if translate:
            self._translations = {'translate_rows': None}
            _widgets.add(self)

    def _on_selected(self, *_):
        if self._suppress:
            return
        current = self.get_active_id()
        if current != self._last_id:
            self._last_id = current
            self.emit('changed')

    def append(self, identifier, text):
        was_empty = not self._row_ids
        self._row_ids.append(identifier)
        source = source_text(text) if self._translate else text
        self._row_sources.append(source)
        self._suppress = True
        try:
            self._model.append(t(source) if self._translate else text)
            if was_empty:
                self.set_selected(Gtk.INVALID_LIST_POSITION)
        finally:
            self._suppress = False

    def remove_all(self):
        self._row_ids.clear()
        self._row_sources.clear()
        self._suppress = True
        try:
            self._model.splice(0, self._model.get_n_items(), None)
        finally:
            self._suppress = False
        self._last_id = None

    def has_id(self, identifier):
        return identifier in self._row_ids

    def get_active_id(self):
        index = self.get_selected()
        return self._row_ids[index] if 0 <= index < len(self._row_ids) else None

    def set_active_id(self, identifier):
        if identifier in self._row_ids:
            self.set_selected(self._row_ids.index(identifier))
        else:
            self.set_selected(Gtk.INVALID_LIST_POSITION)

    def translate_rows(self, _=None):
        # Update display text only: preserve IDs, selection and change handlers.
        if not self._translate:
            return
        selected = self.get_selected()
        self._suppress = True
        try:
            self._model.splice(0, self._model.get_n_items(), [t(text) for text in self._row_sources])
            if selected != Gtk.INVALID_LIST_POSITION and selected < len(self._row_ids):
                self.set_selected(selected)
        finally:
            self._suppress = False
