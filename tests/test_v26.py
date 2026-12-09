import io, struct, unittest
from pathlib import Path
import ext_recovery as R, ewf
from test_v15 import fixture


def checked_fixture(deep=False):
    b, ino, leaf = fixture(deep=deep)
    s=memoryview(b)[1024:2048]; g=memoryview(b)[2048:2080]
    def w(v,off,n=4,buf=s): buf[off:off+n]=v.to_bytes(n,'little')
    w(64,32); w(0x400,100); s[0x175]=1
    s[104:120]=bytes(range(16)); seed=R.crc32c_raw(s[104:120]); w(R.crc32c_raw(s[:1020]),1020)
    w(R.crc32c_raw(b[3072:3080],seed)&65535,24,2,g)
    w(R.crc32c_raw(b[4096:4098],seed)&65535,26,2,g)
    w(R.crc32c_raw(g,R.crc32c_raw(bytes(4),seed))&65535,30,2,g)
    inode=memoryview(b)[ino:ino+128]; iseed=R.crc32c_raw(inode[100:104],R.crc32c_raw((12).to_bytes(4,'little'),seed))
    w(R.crc32c_raw(inode,iseed)&65535,124,2,inode)
    if deep:
        node=memoryview(b)[leaf:leaf+1024]; tail=12+12*84
        w(R.crc32c_raw(node[:tail],iseed),tail,4,node)
    return b,ino,leaf

class V26(unittest.TestCase):
    def plan(self,b):return R.ExtVolume(io.BytesIO(b),0,len(b)).plan(12)
    def test_crc_known_vector(self):self.assertEqual(R.crc32c_raw(b'123456789')^0xffffffff,0xe3069283)
    def test_checked_plan(self):
        b,_,_=checked_fixture();self.assertEqual(self.plan(b)['estado_metadatos'],'crc32c_verificado_en_estructuras_leidas')
    def test_superblock_corrupt(self):
        b,_,_=checked_fixture();b[1024+120]^=1
        with self.assertRaisesRegex(ValueError,'superbloque'):self.plan(b)
    def test_descriptor_corrupt(self):
        b,_,_=checked_fixture();b[2048+12]^=1
        with self.assertRaisesRegex(ValueError,'descriptor'):self.plan(b)
    def test_bitmap_corrupt(self):
        b,_,_=checked_fixture();b[3072+1]^=1
        with self.assertRaisesRegex(ValueError,'bitmap'):self.plan(b)
    def test_inode_corrupt(self):
        b,ino,_=checked_fixture();b[ino+16]^=1
        with self.assertRaisesRegex(ValueError,'inodo'):self.plan(b)
    def test_extent_tree_corrupt(self):
        b,_,leaf=checked_fixture(True);self.assertEqual(self.plan(b)['nodos_externos'],1);b[leaf+8]^=1
        with self.assertRaisesRegex(ValueError,'nodo extent'):self.plan(b)
    def test_ewf_numeric_order(self):
        first=Path('case.E01');self.assertEqual(ewf.validate_segments([first,Path('case.E02')],first),'numerica_verificada')
    def test_ewf_gap(self):
        first=Path('case.E01')
        with self.assertRaisesRegex(ValueError,'incompleta'):ewf.validate_segments([first,Path('case.E03')],first)
    def test_ewf_mixed(self):
        first=Path('case.E01')
        with self.assertRaisesRegex(ValueError,'distintas'):ewf.validate_segments([first,Path('other.E02')],first)
    def test_ewf_extended(self):
        first=Path('case.E01');self.assertEqual(ewf.validate_segments([Path(f'case.E{i:02}') for i in range(1,100)]+[Path('case.EAA')],first),'extendida_verificada')
