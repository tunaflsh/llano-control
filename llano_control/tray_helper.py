"""GTK3 indicator helper; isolated from the application's GTK4 process."""
try:
    from .i18n import t, set_language
except ImportError:
    from i18n import t, set_language
import json
import sys
import threading


def format_tray(data):
    cpu, gpu = data.get('cpu'), data.get('gpu')
    def display(value):
        return '—' if value is None else str(round(value))
    paused = bool(data.get('paused'))
    status = data.get('fan_status') or ''
    cpu_row = 'CPU: ' + display(cpu) + ' °C'
    gpu_row = 'GPU: ' + display(gpu) + ' °C · ' + t(data.get('gpu_name', 'No disponible'))
    control_row = status if status else t('Control del ventilador: pausado' if paused else 'Control del ventilador: activo')
    if paused:
        label = 'CPU ' + display(cpu) + '° · GPU ' + display(gpu) + '° · V12 ' + t('Pausado')
        icon = 'dialog-warning'
    else:
        label = 'CPU ' + display(cpu) + '° · GPU ' + display(gpu) + '° · V12 — RPM'
        icon = 'utilities-system-monitor'
    return {'cpu_row': cpu_row, 'gpu_row': gpu_row, 'control_row': control_row, 'label': label, 'icon': icon}


def main():
    import gi
    gi.require_version('Gtk','3.0')
    gi.require_version('AyatanaAppIndicator3','0.1')
    from gi.repository import Gtk, GLib, AyatanaAppIndicator3 as Indicator

    def emit(event, **values):
        try: print(json.dumps({'event': event, **values}), flush=True)
        except BrokenPipeError: Gtk.main_quit()

    if not Gtk.init_check()[0]: return 1
    indicator=Indicator.Indicator.new('llano-control','utilities-system-monitor',Indicator.IndicatorCategory.HARDWARE)
    indicator.set_status(Indicator.IndicatorStatus.ACTIVE)
    indicator.set_title('Llano Control')
    menu=Gtk.Menu()
    show=Gtk.MenuItem(label=t('Abrir Llano Control')); show.connect('activate',lambda *_: emit('show')); menu.append(show)
    menu.append(Gtk.SeparatorMenuItem())
    rows=[]
    for label in ('CPU: — °C','GPU: — °C','Control del ventilador inactivo.'):
        item=Gtk.MenuItem(label=t(label)); item.set_sensitive(False); menu.append(item); rows.append(item)
    menu.append(Gtk.SeparatorMenuItem())
    quit_item=Gtk.MenuItem(label=t('Salir')); quit_item.connect('activate',lambda *_: emit('quit')); menu.append(quit_item)
    menu.show_all(); indicator.set_menu(menu); indicator.set_secondary_activate_target(show)
    indicator.connect('connection-changed',lambda _,connected: emit('connection',connected=connected))
    emit('connection',connected=indicator.get_property('connected'))

    last_indicator=[None]

    def set_label(item,text):
        if item.get_label()!=text: item.set_label(text)

    def update(data):
        if data.get('quit'): Gtk.main_quit(); return False
        if data.get('language') in ('es','en'): set_language(data['language'])
        set_label(show,t('Abrir Llano Control')); set_label(quit_item,t('Salir'))
        info=format_tray(data)
        set_label(rows[0],info['cpu_row'])
        set_label(rows[1],info['gpu_row'])
        set_label(rows[2],info['control_row'])
        state=(info['label'],info['icon'])
        if state!=last_indicator[0]:
            indicator.set_label(info['label'],'CPU 100° · GPU 100° · V12 2800 RPM')
            indicator.set_icon_full(info['icon'],info['label'])
            last_indicator[0]=state
        return False

    def read_input():
        try:
            for line in sys.stdin:
                try: data=json.loads(line)
                except ValueError: continue
                GLib.idle_add(update,data)
        finally: GLib.idle_add(Gtk.main_quit)
    threading.Thread(target=read_input,daemon=True).start()
    Gtk.main(); return 0

if __name__=='__main__': sys.exit(main())
