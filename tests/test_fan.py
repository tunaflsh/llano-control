import copy,csv,unittest
from pathlib import Path
from unittest.mock import patch
from llano_control.fan import FanController,fan_report,apply_fan,apply_curve_off,rpm_to_percent
from llano_control.core import DEFAULT


def state(first=0x80,percent=40,power=0):
    b=bytes([first,percent,power,3,4,2,127]);return b+bytes([(255-sum(b))&255])

class FanTests(unittest.TestCase):
    def profile(self,mode='Low'):
        p=copy.deepcopy(DEFAULT['profiles']['Equilibrado']);p['mode']=mode;return p
    def test_observed_calibration_and_requested_steps(self):
        self.assertEqual([rpm_to_percent(x) for x in (1300,1550,1800)],[40,50,60])
        self.assertEqual(rpm_to_percent(0),0)
        targets=[rpm_to_percent(x) for x in range(300,2801,100)]
        self.assertEqual(targets[0],1);self.assertEqual(targets[-1],100)
        self.assertEqual(targets,sorted(set(targets)))
    def test_matches_all_labeled_fan_and_power_commands(self):
        with (Path(__file__).parent/'fixtures/usb-events.csv').open() as f:rows=list(csv.DictReader(f))
        count=0
        for r in rows:
            if int(r['file'][:2])<51 or r['kind']!='set':continue
            command=bytes.fromhex(r['payload'])
            prior=[x for x in rows if x['file']==r['file'] and x['kind']=='response' and int(x['frame'])<int(r['frame'])][-1]
            self.assertEqual(fan_report(bytes.fromhex(prior['payload']),command[1],bool(command[0]),not bool(command[2])),command)
            count+=1
        self.assertEqual(count,59)
    def test_rgb_preserved_and_pc_control_only_explicit(self):
        for power in (0,1):
            for manual in (0x80,0x88):
                before=state(manual,power=power)
                report=fan_report(before,60)
                self.assertEqual(report[0],0);self.assertEqual(report[2:7],before[2:7])
                self.assertEqual(fan_report(before,60,True)[0],1)
    def test_physical_manual_and_off_stop_without_write(self):
        for before in (state(0x88),state(power=1)):
            class Device:
                def __enter__(self):return self
                def __exit__(self,*_):pass
                def state(self):return before
                def send(self,report):raise AssertionError('must not override hardware')
            self.assertTrue(apply_fan({'percent':60},Device)['paused'])
    def test_verify_write_and_noop(self):
        class Device:
            def __init__(self):self.value=state();self.sent=[]
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def state(self):return self.value
            def send(self,report):
                self.sent.append(report);self.value=state(percent=report[1],power=report[2])
        d=Device()
        with patch('llano_control.fan.time.sleep'):
            self.assertFalse(apply_fan({'percent':40},lambda:d)['changed'])
            self.assertTrue(apply_fan({'percent':60,'take_control':True,'power':True},lambda:d)['changed'])
        self.assertEqual(len(d.sent),1)
    def test_missing_sensor_pauses_and_fixed_manual_needs_none(self):
        c=FanController(self.profile())
        with self.assertRaises(ValueError):c.plan(None,0)
        self.assertFalse(c.active)
        self.assertIsNotNone(FanController(self.profile('Manual')).plan(None,0))

    def test_transient_missing_sensor_waits_and_resumes(self):
        c=FanController(self.profile('Low'))
        self.assertIsNotNone(c.plan(50,0))
        c.completed({'power':True})
        self.assertIsNone(c.plan(None,5))
        self.assertTrue(c.active); self.assertTrue(c.waiting_sensor); self.assertEqual(c.next_due,10)
        job=c.plan(70,10)
        self.assertIsNotNone(job); self.assertFalse(c.waiting_sensor)
    def test_curves_throttle_and_applied_snapshot(self):
        for mode,low,high in [('Low',300,1000),('Medium',600,2000),('High',1000,2800)]:
            profile=self.profile(mode);c=FanController(profile)
            profile['mode']='Manual'
            first=c.plan(30,0)
            self.assertEqual(first['percent'],rpm_to_percent(low));self.assertTrue(first['take_control'])
            c.completed({'power':True})
            self.assertIsNone(c.plan(90,4))
            last=c.plan(90,5);self.assertEqual(last['percent'],rpm_to_percent(high));self.assertFalse(last['take_control'])
            c.completed({'paused':True});self.assertIsNone(c.plan(90,10))
    def test_readback_mismatch_fails(self):
        class Device:
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def state(self):return state()
            def send(self,_):pass
        with patch('llano_control.fan.time.sleep'),self.assertRaises(OSError):apply_fan({'percent':60},Device)

    def test_zero_percent_is_accepted_at_protocol_layer(self):
        before=state(percent=8,power=0)
        report=fan_report(before,0,take_control=True,power=True)
        self.assertEqual(report[1],0); self.assertEqual(report[2],0)
        self.assertEqual(sum(report)&255,255)
        class Device:
            def __init__(self):self.value=before;self.sent=[]
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def state(self):return self.value
            def send(self,report):
                self.sent.append(report);self.value=state(percent=report[1],power=report[2])
        d=Device()
        with patch('llano_control.fan.time.sleep'):
            result=apply_fan({'percent':0,'take_control':True,'power':True},lambda:d)
        self.assertEqual(result['percent'],0)
        self.assertTrue(result['changed'])
        self.assertEqual(len(d.sent),1)

    def test_custom_curve_powers_off_and_back_on(self):
        p=self.profile('Custom');p['curve']=[[20,0],[40,0],[60,1000],[90,2800]]
        p['hold']=10
        c=FanController(p)
        self.assertEqual(c.plan(30,0),{'operation':'curve_off'})
        c.completed({'curve_off':True,'power':False})
        for now in (5,10):
            self.assertEqual(c.plan(50,now),{'operation':'curve_off'})
        job=c.plan(50,15)
        self.assertTrue(job['take_control']); self.assertTrue(job['power'])
        self.assertGreater(job['percent'],0)

        c=FanController(p)
        self.assertEqual(c.plan(30,0),{'operation':'curve_off'})
        c.completed({'curve_off':True,'power':False})
        self.assertEqual(c.plan(50,5),{'operation':'curve_off'})
        self.assertEqual(c.plan(20,10),{'operation':'curve_off'})
        self.assertEqual(c.plan(50,15),{'operation':'curve_off'})
        self.assertEqual(c.plan(50,20),{'operation':'curve_off'})
        job=c.plan(50,25)
        self.assertTrue(job['take_control']); self.assertGreater(job['percent'],0)

    def test_curve_off_powers_off_and_respects_manual(self):
        class Device:
            def __init__(self,first=0x80,power=0):
                self.value=state(first=first,percent=1,power=power);self.sent=[]
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def state(self):return self.value
            def send(self,report):
                self.sent.append(report);self.value=state(percent=report[1],power=report[2])
        d=Device()
        with patch('llano_control.fan.time.sleep'):
            result=apply_curve_off(lambda:d)
        self.assertTrue(result['curve_off']); self.assertEqual(d.value[2],1)
        self.assertEqual(len(d.sent),1)
        manual=Device(0x88,0)
        with patch('llano_control.fan.time.sleep'):
            result=apply_curve_off(lambda:manual)
        self.assertTrue(result['paused']); self.assertEqual(manual.value[2],0)
        self.assertEqual(manual.sent,[])

    def test_enforce_pc_control_reclaims_manual_and_off_without_extra_writes(self):
        class Device:
            def __init__(self,first=0x80,percent=40,power=0):
                self.value=state(first=first,percent=percent,power=power);self.sent=[]
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def state(self):return self.value
            def send(self,report):
                self.sent.append(report)
                self.value=state(first=0x80 if report[0] else self.value[0],percent=report[1],power=report[2])
        # Steady state: no USB write even when enforce=True.
        steady=Device(0x80,40,0)
        with patch('llano_control.fan.time.sleep'):
            res=apply_fan({'percent':40,'enforce':True,'power':True},lambda:steady)
        self.assertFalse(res['paused']); self.assertFalse(res['changed']); self.assertEqual(steady.sent,[])
        # Physical manual touch: reclaims PC control (byte 0 = 1).
        manual=Device(0x88,20,0)
        with patch('llano_control.fan.time.sleep'):
            res=apply_fan({'percent':60,'enforce':True,'power':True},lambda:manual)
        self.assertFalse(res['paused']); self.assertTrue(res['changed']); self.assertEqual(res['percent'],60)
        self.assertEqual(manual.sent[0][0],1)
        # Accidental physical power-off: powers back on and reclaims control.
        powered_off=Device(0x80,40,1)
        with patch('llano_control.fan.time.sleep'):
            res=apply_fan({'percent':60,'enforce':True,'power':True},lambda:powered_off)
        self.assertFalse(res['paused']); self.assertTrue(res['power']); self.assertEqual(powered_off.sent[0][0],1)
        # Curve off with enforce=True stays off when brushed while already off, and reclaims when on in manual.
        brushed_off=Device(0x88,1,1)
        with patch('llano_control.fan.time.sleep'):
            res=apply_curve_off(lambda:brushed_off,enforce=True)
        self.assertTrue(res['curve_off']); self.assertFalse(res['changed']); self.assertEqual(brushed_off.sent,[])
        manual_on=Device(0x88,40,0)
        with patch('llano_control.fan.time.sleep'):
            res=apply_curve_off(lambda:manual_on,enforce=True)
        self.assertTrue(res['curve_off']); self.assertTrue(res['changed']); self.assertEqual(manual_on.sent[0][0],1)
        # FanController passes enforce flag when enabled in profile.
        p=self.profile('Custom'); p['curve']=[[20,0],[40,0],[60,1000],[90,2800]]; p['enforce_pc_control']=True
        c=FanController(p)
        self.assertEqual(c.plan(30,0),{'operation':'curve_off','enforce':True})
        c.completed({'curve_off':True,'power':False})
        c.curve_off=False
        job=c.plan(60,5)
        self.assertTrue(job['enforce']); self.assertTrue(job['power']); self.assertFalse(job['take_control'])

    def test_reclaim_requests_take_control_once_after_wake(self):
        c=FanController(self.profile('Low'))
        c.completed({'power':True})
        c.reclaim=True
        job=c.plan(60,5)
        self.assertTrue(job['take_control']); self.assertTrue(job['power'])
        c.completed({'power':True})
        self.assertFalse(c.reclaim)
        next_job=c.plan(60,10)
        self.assertFalse(next_job['take_control'])
        # Curve-off reclaim also passes enforce=True once.
        p=self.profile('Custom'); p['curve']=[[20,0],[40,0],[60,1000],[90,2800]]
        c2=FanController(p)
        c2.completed({'curve_off':True,'power':False})
        c2.reclaim=True
        self.assertEqual(c2.plan(30,5),{'operation':'curve_off','enforce':True})
        c2.completed({'curve_off':True,'power':False})
        self.assertEqual(c2.plan(30,10),{'operation':'curve_off'})
