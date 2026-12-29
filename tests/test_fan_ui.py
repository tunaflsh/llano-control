import copy,unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
from llano_control.gui import App
from llano_control.core import DEFAULT
from llano_control.fan import FanController, TRANSIENT_RETRY_LIMIT, is_transient_error

class FanUITests(unittest.TestCase):
    def test_automatic_cycle_does_not_flash_controls_or_progress(self):
        controller=FanController(copy.deepcopy(DEFAULT['profiles']['Equilibrado']))
        controller.initial=False
        app=SimpleNamespace(fan_controller=controller,hardware_busy=lambda:False,
                            executor=Mock(),fan_status=Mock(),update_hardware_buttons=Mock())
        App.drive_fan(app,{'cpu':{'temp':60}})
        self.assertTrue(app.fan_busy);self.assertFalse(app.fan_explicit)
        app.fan_status.set_text.assert_not_called();app.update_hardware_buttons.assert_not_called()
        app.executor.submit.assert_called_once()
    def test_background_busy_keeps_buttons_enabled(self):
        buttons=[Mock() for _ in range(4)]
        for button in buttons:button.get_sensitive.return_value=True
        app=SimpleNamespace(rgb_busy=False,power_busy=False,fan_explicit=False,fan_busy=True,
                            apply_button=buttons[0],fan_stop=buttons[1],rgb_apply=buttons[2],power_toggle=buttons[3])
        App.update_hardware_buttons(app)
        for button in buttons:button.set_sensitive.assert_not_called()
    def test_click_during_background_cycle_is_queued_and_delivered(self):
        controller=SimpleNamespace(active=False)
        app=SimpleNamespace(fan_busy=True,fan_explicit=False,update_hardware_buttons=Mock(),
                            closed=False,fan_controller=controller)
        callback=Mock()
        self.assertTrue(App.defer_during_fan(app,callback,True))
        with patch('llano_control.gui.GLib.idle_add') as idle:
            App.fan_finished(app,controller,None,None)
        idle.assert_called_once_with(callback,True)
        self.assertIsNone(app.pending_hardware_action)

    def test_sleep_pauses_usb_work_and_delays_resume_after_wake(self):
        controller=FanController(copy.deepcopy(DEFAULT['profiles']['Equilibrado']))
        controller.initial=False; controller.transient_errors=2
        app=SimpleNamespace(closed=False,sleeping=False,sleep_epoch=0,fan_controller=controller,
                            hardware_busy=lambda:False,executor=Mock(),fan_status=Mock(),
                            update_hardware_buttons=Mock())
        App.on_sleep(app,True)
        self.assertTrue(app.sleeping); self.assertEqual(app.sleep_epoch,1)
        App.drive_fan(app,{'cpu':{'temp':60}})
        app.executor.submit.assert_not_called()
        with patch('llano_control.gui.time.monotonic',return_value=100.0):
            App.on_sleep(app,False)
        self.assertFalse(app.sleeping); self.assertEqual(app.sleep_epoch,2)
        self.assertEqual(controller.transient_errors,0)
        self.assertTrue(controller.reclaim)
        self.assertEqual(controller.next_due,102.0)

    def test_inflight_error_across_sleep_does_not_pause_controller(self):
        controller=FanController(copy.deepcopy(DEFAULT['profiles']['Equilibrado']))
        controller.initial=False
        app=SimpleNamespace(closed=False,sleeping=False,sleep_epoch=2,fan_controller=controller,
                            fan_busy=True,fan_explicit=False,pending_hardware_action=None,
                            fan_status=Mock(),update_hardware_buttons=Mock())
        App.fan_finished(app,controller,None,"[Errno 13] Permission denied: '/dev/hidraw1'",sleep_epoch=0)
        self.assertTrue(controller.active)
        self.assertEqual(controller.transient_errors,0)
        app.fan_status.set_text.assert_not_called()

    def test_early_worker_skip_with_none_result_keeps_controller_active(self):
        controller=FanController(copy.deepcopy(DEFAULT['profiles']['Equilibrado']))
        controller.initial=False
        app=SimpleNamespace(closed=False,sleeping=True,sleep_epoch=1,fan_controller=controller,
                            fan_busy=True,fan_explicit=False,pending_hardware_action=None,
                            fan_status=Mock(),update_hardware_buttons=Mock())
        App.fan_finished(app,controller,None,None,sleep_epoch=0)
        self.assertTrue(controller.active)
        app.fan_status.set_text.assert_not_called()

    def test_transient_permission_error_retries_then_recovers_or_pauses(self):
        controller=FanController(copy.deepcopy(DEFAULT['profiles']['Equilibrado']))
        controller.initial=False
        app=SimpleNamespace(closed=False,sleeping=False,sleep_epoch=0,fan_controller=controller,
                            fan_busy=True,fan_explicit=False,pending_hardware_action=None,
                            fan_status=Mock(),update_hardware_buttons=Mock(),update_power_indicator=Mock())
        self.assertTrue(is_transient_error("[Errno 13] Permiso denegado: '/dev/hidraw1'"))
        self.assertFalse(is_transient_error('Consigna no confirmada o RGB cambió / Target not confirmed or RGB changed'))
        for attempt in range(1,TRANSIENT_RETRY_LIMIT+1):
            with patch('llano_control.gui.time.monotonic',return_value=10.0*attempt):
                App.fan_finished(app,controller,None,"[Errno 13] Permission denied: '/dev/hidraw1'",sleep_epoch=0)
            self.assertTrue(controller.active)
            self.assertEqual(controller.transient_errors,attempt)
            self.assertEqual(controller.next_due,10.0*attempt+5)
        # Next failure exceeds retry budget and pauses.
        App.fan_finished(app,controller,None,"[Errno 13] Permission denied: '/dev/hidraw1'",sleep_epoch=0)
        self.assertFalse(controller.active)
        # Success resets transient error counter.
        controller.active=True; controller.transient_errors=2
        App.fan_finished(app,controller,{'paused':False,'percent':40,'power':True,'changed':False},None,sleep_epoch=0)
        self.assertTrue(controller.active); self.assertEqual(controller.transient_errors,0)

    def test_initial_apply_and_protocol_errors_pause_immediately(self):
        controller=FanController(copy.deepcopy(DEFAULT['profiles']['Equilibrado']))
        app=SimpleNamespace(closed=False,sleeping=False,sleep_epoch=0,fan_controller=controller,
                            fan_busy=True,fan_explicit=True,pending_hardware_action=None,
                            fan_status=Mock(),update_hardware_buttons=Mock())
        App.fan_finished(app,controller,None,"[Errno 13] Permission denied: '/dev/hidraw1'",sleep_epoch=0)
        self.assertFalse(controller.active)

        controller2=FanController(copy.deepcopy(DEFAULT['profiles']['Equilibrado']))
        controller2.initial=False
        app.fan_controller=controller2
        App.fan_finished(app,controller2,None,'Consigna no confirmada o RGB cambió / Target not confirmed or RGB changed',sleep_epoch=0)
        self.assertFalse(controller2.active)

    def test_transient_missing_sensor_and_error_sample_do_not_pause_controller(self):
        profile=copy.deepcopy(DEFAULT['profiles']['Equilibrado']); profile['mode']='Low'
        controller=FanController(profile); controller.initial=False
        app=SimpleNamespace(closed=False,sleeping=False,sleep_epoch=0,fan_controller=controller,
                            hardware_busy=lambda:False,executor=Mock(),fan_status=Mock(),
                            update_hardware_buttons=Mock())
        App.drive_fan(app,{'cpu':{'temp':None},'gpus':[]})
        self.assertTrue(controller.active); self.assertTrue(controller.waiting_sensor)
        app.executor.submit.assert_not_called()
        app.fan_status.set_text.assert_called_once()
        # Error sample in receive() does not call drive_fan at all.
        win=Mock(); win.get_visible.return_value=False
        recv_app=SimpleNamespace(closed=False,win=win,sample_started=0,tick=Mock(),
                                 drive_fan=Mock(),send_tray=Mock())
        with patch('llano_control.gui.GLib.timeout_add',return_value=1):
            App.receive(recv_app,{'error':'Transient failure'})
        recv_app.drive_fan.assert_not_called()
