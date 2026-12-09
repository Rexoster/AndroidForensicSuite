import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
import supervised_install as S
import setup_core as C
from pip._vendor.packaging.tags import Tag
from pip._vendor.packaging.utils import parse_wheel_filename

class SupervisedSetup(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.base=Path(self.t.name)
    def inventory(self,existing=()):
        return {k:{'ruta':str(self.base/k) if k in existing else ''} for k in S.ORDER}
    def test_explicit_consent(self):
        with patch.object(S.T,'inventory') as i:
            with self.assertRaises(ValueError):S.execute(['adb'],{},self.base)
            i.assert_not_called()
    def test_existing_not_executed(self):
        with patch.object(S.T,'inventory',return_value=self.inventory(S.ORDER)),patch.object(S,'install_winget') as w,patch.object(S,'install_wheels') as m,patch.object(S.D,'install_archive') as a:
            _,r=S.execute(S.ORDER,{},self.base,lambda x:None,approved=True)
            self.assertEqual(len(r['intentos']),12);w.assert_not_called();m.assert_not_called();a.assert_not_called()
            self.assertTrue(all(x['estado']=='conservado_sin_validar' for x in r['intentos'].values()))
    def test_failure_stops_batch(self):
        with patch.object(S.T,'inventory',return_value=self.inventory()),patch.object(S,'install_winget',side_effect=RuntimeError('simulated denial')) as w:
            _,r=S.execute(['adb','java','crypto'],{},self.base,lambda x:None,approved=True)
            self.assertEqual(r['estado'],'interrumpido_por_error');self.assertEqual(r['intentos']['crypto']['estado'],'pendiente_tras_error');self.assertEqual(w.call_count,1)
            self.assertTrue((self.base/'ultima_instalacion.json').exists())
    def test_all_install_routes(self):
        with patch.object(S.T,'inventory',return_value=self.inventory()),patch.object(S.T,'locate_passive',return_value='localizado'),patch.object(S,'install_winget') as w,patch.object(S.D,'install_archive',return_value=str(self.base/'tool')) as a,patch.object(S,'install_wheels',return_value=[]) as m:
            _,r=S.execute(S.ORDER,{},self.base,lambda x:None,approved=True)
            self.assertEqual((w.call_count,a.call_count,m.call_count),(6,3,3));self.assertEqual(len(r['intentos']),12)
    def metadata(self):
        f='Pillow-12.3.0-cp313-cp313-win_amd64.whl'
        return {'info':{'name':'Pillow','version':'12.3.0'},'urls':[{'filename':f,'url':'https://files.pythonhosted.org/packages/'+f,'digests':{'sha256':'a'*64},'size':100,'packagetype':'bdist_wheel'}]}
    def test_wheel_match(self):
        result=S.select_wheel('Pillow','12.3.0',self.metadata(),[Tag('cp313','cp313','win_amd64')],parse_wheel_filename)
        self.assertEqual(result[3],'a'*64)
    def test_wheel_rejections(self):
        for field,value in [('url','https://evil.example/Pillow-12.3.0-cp313-cp313-win_amd64.whl'),('digests',{}),('yanked',True),('packagetype','sdist')]:
            d=self.metadata();d['urls'][0][field]=value
            with self.assertRaises(ValueError):S.select_wheel('Pillow','12.3.0',d,[Tag('cp313','cp313','win_amd64')],parse_wheel_filename)
    def test_package(self):self.assertIn('supervised_install.py',C.FILES)
