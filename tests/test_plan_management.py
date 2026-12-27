import tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
from pmw import plan_store,plan_catalogs
from pmw.admin_service import Admin,run_command

class Plans(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=plan_store.PlanStore(Path(self.temp.name)/'plans')
        self.groups={g['id']:g for g in plan_catalogs.plan_rows()}
        self.ham=dict(self.groups['ham2']['presets'][0],allow_extended_tuning=True)
        self.ham.pop('name')
    def tearDown(self):self.temp.cleanup()
    def test_presets_exact(self):
        self.assertEqual(len(self.groups['marine']['channels']),93)
        self.assertEqual(len(self.groups['lpd']['channels']),69)
        for group in self.groups.values():
            for preset in group['presets']:
                req={k:v for k,v in preset.items() if k!='name'}
                req['allow_extended_tuning']=True
                self.assertTrue(plan_store.require_activatable(req)['activation_allowed'],preset['name'])
        for preset in self.groups['ham70']['presets']:
            if preset['name'].startswith(('RU1.6','RU7.6')):
                self.assertEqual(len(preset['channels']),30,preset['name'])
                self.assertEqual(len({r['frequency_hz'] for r in preset['channels']}),30)
        fs={r['frequency_hz'] for r in self.ham['channels']}
        self.assertEqual(len(fs),30)
        self.assertEqual(fs,set(range(145000000,145175001,25000))|set(range(145600000,145775001,25000))|set(range(145250000,145575001,25000)))
        with self.assertRaisesRegex(ValueError,'off-grid'):
            plan_store.validate({'channels':[{'channel':'a','frequency_hz':145000000,'mode':'NFM'},{'channel':'b','frequency_hz':145012500,'mode':'IQ'}],'allow_extended_tuning':True})
        with self.assertRaises(ValueError):
            plan_store.validate({'channels':[{'channel':'a','frequency_hz':300050000,'mode':'NFM'},{'channel':'b','frequency_hz':336050000,'mode':'NFM'}]})
    def test_store(self):
        old=plan_store.launch_descriptor('active',self.store)
        x=self.store.stage(self.ham)
        self.store.save('HAM 2m',self.ham)
        self.assertEqual(self.store.library()['HAM 2m'],x['request'])
        self.assertEqual(old,plan_store.launch_descriptor('active',self.store))
        self.assertNotEqual(old,plan_store.launch_descriptor('candidate',self.store))
        self.store.commit(x['preview']['plan_id']);self.store.discard()
        self.assertEqual(self.store.active(),x)
        with self.assertRaises(ValueError):self.store.candidate()
        self.store.delete('HAM 2m');self.assertEqual(self.store.library(),{})
        symlink=self.store.root/plan_store.LIBRARY
        symlink.unlink()
        symlink.symlink_to('/dev/null')
        with self.assertRaises(OSError):self.store.library()
    def test_controller_success_rollback(self):
        for failure in (False,True):
            with self.subTest(failure=failure):
                # New store for each transaction.
                store=plan_store.PlanStore(Path(self.temp.name)/('t'+str(failure)))
                commands=[]
                def health(config,boot,ais=False):
                    return dict(radio='adapter_connected',boot_id=boot,plan_id=config['plan_id'],hardware_channels=30,dma_backend='native',squelch={'mode':'fm_auto_v2'},ais_requested=ais,dma_reader_pages_read=2,dma_reader_sticky_errno=0)
                h=[health(plan_store.FACTORY,'old')]
                def run(cmd):
                    commands.append(cmd)
                    if cmd=='status':return (0,'PMW bench is stopped.' if h[0] is None else 'process exists')
                    if cmd=='recovery_stop':h[0]=None;return (0,'stopped')
                    if cmd=='start_plan_internal':
                        h[0]=health(store.candidate()['preview'],'new')
                        if failure:h[0]['radio']='adapter_error'
                        return (0,'started')
                    if cmd=='recovery_start_fm':
                        h[0]=health(plan_store.FACTORY,'rollback');return (0,'started')
                    raise AssertionError(cmd)
                a=Admin(run,lambda:h[0],fm_sql=True,plans=store,recovery_path=None,stop_intent=lambda:False,activation_timeout=.2)
                a.capture_status=lambda:None
                self.assertTrue(a.submit({'action':'plan_apply','request':self.ham,'confirm_plan':True,'ais':False}))
                a.worker.join(3)
                self.assertFalse(a.worker.is_alive())
                self.assertEqual(a.action['state'],'error' if failure else 'success',a.action)
                self.assertEqual(h[0]['boot_id'],'rollback' if failure else 'new')
                self.assertEqual(store.active() is None,failure)
                self.assertFalse((store.root/plan_store.PENDING).exists())
                self.assertIn('recovery_start_fm',commands) if failure else self.assertNotIn('recovery_start_fm',commands)
    def test_guardrails(self):
        with patch('pmw.admin_service._run_fixed',return_value=(0,'ok')) as run:
            run_command('start_plan_internal_ais')
            self.assertEqual(run.call_args.args[1]['PMW_PLAN_CANDIDATE'],'1')
            self.assertEqual(run.call_args.args[1]['PMW_RECOVERY_INTERNAL'],'1')
            self.assertEqual(run.call_args.args[1]['PMW_AIS_DECODE'],'1')
        req={'channels':[{'channel':str(i),'frequency_hz':145250000+i*25000,'mode':'IQ'} for i in range(30)],'allow_extended_tuning':True}
        self.assertFalse(plan_store.validate(req)['activation_allowed'])
        a=Admin(fm_sql=True,recovery_path=None,plans=self.store)
        with self.assertRaises(ValueError):a.submit({'action':'plan_apply','request':self.ham,'confirm_plan':False,'ais':False})
        with self.assertRaisesRegex(ValueError,'AIS'):a.submit({'action':'plan_apply','request':self.ham,'confirm_plan':True,'ais':True})
