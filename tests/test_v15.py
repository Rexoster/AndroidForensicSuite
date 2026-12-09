import io, json, struct, tempfile, threading, unittest
from pathlib import Path
import engine as E, ext_recovery as R, setup_core

# A small synthetic EXT4-like image. No real personal data.
def fixture(deep=False,free=False,offset=0):
    b=bytearray(offset+64*1024); s=offset+1024
    def w(pos,v,n=4):b[pos:pos+n]=v.to_bytes(n,'little')
    for pos,v in [(0,16),(4,64),(20,1),(24,0),(32,63),(40,16),(76,1),(96,0x40)]:w(s+pos,v)
    w(s+56,0xef53,2);w(s+88,128,2)
    for pos,v in [(0,3),(4,4),(8,5)]:w(offset+2048+pos,v)
    # block allocation bitmap (block n corresponds to bit n-1)
    for n in [1,2,3,4,5,6] + ([] if free else [10,20,30]):
        i=n-1;b[offset+3072+i//8]|=1<<(i%8)
    # inode 12; non-contiguous extents, logical hole at block 1
    ino=offset+5120+11*128
    if not free:b[offset+4096+1]|=1<<3
    w(ino,0x81a4,2);w(ino+4,2500);w(ino+32,0x80000);w(ino+20,123 if free else 0)
    root=ino+40
    if deep:
        struct.pack_into('<4H',b,root,0xf30a,1,4,1);struct.pack_into('<IIHH',b,root+12,0,10,0,0);leaf=offset+10240
        struct.pack_into('<4H',b,leaf,0xf30a,2,84,0)
    else:
        leaf=root;struct.pack_into('<4H',b,leaf,0xf30a,2,4,0)
    struct.pack_into('<IHHI',b,leaf+12,0,1,0,20);struct.pack_into('<IHHI',b,leaf+24,2,1,0,30)
    b[offset+20*1024:offset+21*1024]=b'A'*1024;b[offset+30*1024:offset+31*1024]=b'B'*1024
    return b,ino,leaf

class ExtTest(unittest.TestCase):
    def plan(self,b,off=0):return R.ExtVolume(io.BytesIO(b),off,len(b)).plan(12)
    def test_inline_root(self):
        b,_,_=fixture();p=self.plan(b);self.assertEqual([e['fisico'] for e in p['extents']],[20,30]);self.assertTrue(p['asignado_segun_bitmap'])
    def test_external_leaf(self):
        b,_,_=fixture(deep=True);self.assertEqual(self.plan(b)['nodos_externos'],1)
    def test_partition_offset(self):
        b,_,_=fixture(offset=4096);self.assertEqual(self.plan(b,4096)['offset_particion_bytes'],4096)
    def test_free_candidate(self):
        b,_,_=fixture(free=True);self.assertFalse(self.plan(b)['asignado_segun_bitmap'])
    def test_reused_block(self):
        b,_,_=fixture(free=True);b[3072+19//8]|=1<<(19%8)
        with self.assertRaisesRegex(ValueError,'reutilización'):self.plan(b)
    def test_encrypted_rejected(self):
        b,i,_=fixture();struct.pack_into('<I',b,i+32,0x80800)
        with self.assertRaisesRegex(ValueError,'cifrados'):self.plan(b)
    def test_physical_overlap(self):
        b,_,leaf=fixture();struct.pack_into('<I',b,leaf+32,20)
        with self.assertRaisesRegex(ValueError,'solapados'):self.plan(b)
    def test_logical_overlap(self):
        b,_,leaf=fixture();struct.pack_into('<H',b,leaf+16,3)
        with self.assertRaisesRegex(ValueError,'solapado'):self.plan(b)
    def test_unwritten_zero(self):
        b,_,leaf=fixture();struct.pack_into('<H',b,leaf+28,32769)
        with tempfile.TemporaryDirectory() as d:
            v=R.ExtVolume(io.BytesIO(b),0,len(b));t=Path(d)/'file';v.export(v.plan(12),t);self.assertEqual(t.read_bytes(),b'A'*1024+b'\0'*1476)
    def test_truncated(self):
        b,_,_=fixture()
        with self.assertRaisesRegex(ValueError,'Geometría'):self.plan(b[:-1024])
    def test_cancel(self):
        b,_,_=fixture();e=threading.Event();e.set()
        with self.assertRaises(E.Cancelled):R.ExtVolume(io.BytesIO(b),0,len(b),e).plan(12)
    def test_full_export(self):
        b,_,_=fixture(deep=True,free=True)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'disk.raw';p.write_bytes(b);h=E.sha256(p);c=R.recover(p,Path(d)/'cases',12);r=json.loads((c/'ext4_inodo.json').read_text());self.assertEqual(r['estado'],'candidato_residual_no_confirmado',r);out=c/r['archivo'];self.assertEqual(out.read_bytes(),b'A'*1024+b'\0'*1024+b'B'*452);self.assertEqual(E.sha256(p),h);self.assertEqual(E.sha256(out),r['sha256'])
    def test_no_export_on_error(self):
        b,_,_=fixture(free=True);b[3072+19//8]|=1<<(19%8)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'disk.raw';p.write_bytes(b);c=R.recover(p,Path(d)/'cases',12);self.assertFalse(list(c.glob('*.bin')));self.assertEqual(json.loads((c/'caso.json').read_text())['estado'],'error')
    def test_install(self):self.assertIn('ext_recovery.py',setup_core.FILES)
