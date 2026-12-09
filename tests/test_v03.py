import hashlib, io, json, shutil, struct, tempfile, threading, unittest, wave, zlib, subprocess
from pathlib import Path
import engine as E, images, recovery, partitions, advanced, formats
from test_engine import png

silent=lambda _:None

def gpt_image(bad=False, backup=False):
    sector=512; total=100; image=bytearray(total*sector); image[510:512]=b'\x55\xaa'; image[450]=0xee; struct.pack_into('<II',image,454,1,99)
    ent=bytearray(128*4); ent[:16]=bytes(range(1,17)); ent[16:32]=bytes(range(17,33)); struct.pack_into('<QQ',ent,32,10,20); ent[56:72]='userdata'.encode('utf-16-le')
    for lba,other,table in [(1,99,2)]+([(99,1,98)] if backup else []):
        h=bytearray(512); h[:8]=b'EFI PART'; struct.pack_into('<II',h,8,0x10000,92); struct.pack_into('<QQQQ',h,24,lba,other,3,97); struct.pack_into('<QIII',h,72,table,4,128,zlib.crc32(ent)); struct.pack_into('<I',h,16,zlib.crc32(h[:92])); image[lba*sector:(lba+1)*sector]=h; image[table*sector:table*sector+len(ent)]=ent
    if bad: image[2*sector+40]^=1
    return bytes(image)

class V03(unittest.TestCase):
    def setUp(self): self.t=tempfile.TemporaryDirectory(); self.p=Path(self.t.name); self.out=self.p/'out'
    def tearDown(self): self.t.cleanup()
    def file(self,name,data): p=self.p/name; p.write_bytes(data); return p
    def read(self,p): return json.loads(p.read_text(encoding='utf-8'))
    def test_split_seek(self):
        a=self.file('a',b'abc'); b=self.file('b',b'defghi'); c=self.file('c',b'j'); s=images.SplitImage([a,b,c])
        with s.open() as f:
            self.assertEqual(f.read(5),b'abcde'); self.assertEqual(f.seek(-2,1),3); self.assertEqual(f.read(4),b'defg'); self.assertEqual(f.seek(-2,2),8); self.assertEqual(f.read(),b'ij'); f.seek(100); self.assertEqual(f.read(),b'')
        self.assertEqual(E.sha256(s),hashlib.sha256(b'abcdefghij').hexdigest())
    def test_split_carve(self):
        data=b'xx'+png()+b'noise'; a=self.file('a',data[:5]); b=self.file('b',data[5:13]); c=self.file('c',data[13:]); case=E.carve_image(images.SplitImage([a,b,c]),self.out,log=silent)
        self.assertEqual(list((case/'recuperados').iterdir())[0].read_bytes(),png()); self.assertEqual(self.read(case/'partes_iniciales.json'),self.read(case/'partes_finales.json')); self.assertTrue(self.read(case/'caso.json')['origen_sin_cambios']); self.assertEqual(a.read_bytes()+b.read_bytes()+c.read_bytes(),data)
    def test_split_duplicate(self):
        a=self.file('a',b'a'); self.assertRaises(ValueError,images.SplitImage,[a,a])
    def test_split_truncation(self):
        a=self.file('a',b'a'); b=self.file('b',b'bc'); s=images.SplitImage([a,b]); b.write_bytes(b'b'); self.assertRaises(OSError,s.open)
    def test_split_cancel(self):
        a=self.file('a',b'a'); b=self.file('b',b'bc'); e=threading.Event(); e.set(); c=E.carve_image(images.SplitImage([a,b]),self.out,log=silent,cancel=e); self.assertEqual(self.read(c/'caso.json')['estado'],'cancelado')
    def test_gpt_valid(self):
        data=gpt_image(backup=True); r=partitions.scan(io.BytesIO(data),len(data)); self.assertEqual(len(r['gpt']),2); self.assertTrue(all(g['valida'] for g in r['gpt'])); self.assertEqual(r['gpt'][0]['entradas'][0]['nombre'],'userdata')
    def test_gpt_corrupt_primary_backup_valid(self):
        data=gpt_image(bad=True,backup=True); r=partitions.scan(io.BytesIO(data),len(data)); self.assertFalse(r['gpt'][0]['valida']); self.assertTrue(r['gpt'][1]['valida']); self.assertEqual(r['gpt'][0]['entradas'],[])
    def test_gpt_header_crc(self):
        d=bytearray(gpt_image()); d[512+56]^=1; r=partitions.scan(io.BytesIO(d),len(d)); self.assertFalse(r['gpt'][0]['crc_cabecera_valido'])
    def test_gpt_case(self):
        p=self.file('disk',gpt_image()); c=advanced.inspect_image(p,self.out,silent); self.assertTrue(self.read(c/'particiones.json')['gpt'][0]['valida']); self.assertTrue(self.read(c/'caso.json')['origen_sin_cambios'])
    def test_reconstruct(self):
        p=self.file('image',b'AAAAzzBBBBxxCCCC'); c=recovery.reconstruct(p,self.out,[(10,2),(0,4),(6,4)],silent); self.assertEqual((c/'reconstruido.bin').read_bytes(),b'xxAAAABBBB'); self.assertEqual(self.read(c/'caso.json')['sha256_salida'],E.sha256(c/'reconstruido.bin')); self.assertTrue(self.read(c/'caso.json')['origen_sin_cambios'])
    def test_ranges_invalid(self):
        p=self.file('image',b'12345'); self.assertRaises(ValueError,recovery.reconstruct,p,self.out,[(0,4),(3,1)]); self.assertRaises(ValueError,recovery.reconstruct,p,self.out,[(4,3)]); self.assertEqual(recovery.ranges_parse('0x10,4\n 3,2'),[(16,4),(3,2)])
    def test_reconstruct_cancel(self):
        p=self.file('image',b'12345'); e=threading.Event(); e.set(); c=recovery.reconstruct(p,self.out,[(0,5)],silent,e); self.assertEqual(self.read(c/'caso.json')['estado'],'cancelado'); self.assertFalse((c/'reconstruido.bin').exists())
    def test_fragmented_mp4(self):
        def box(k,b): return struct.pack('>I4s',len(b)+8,k)+b
        init=box(b'ftyp',b'isom\0\0\0\0')+box(b'moov',b'index'); data=init+box(b'moof',b'frag')+box(b'mdat',b'123')+box(b'moof',b'frag2')+box(b'mdat',b'456'); partial=data+box(b'moof',b'unfinished'); self.assertEqual(formats.mp4_end(io.BytesIO(partial),0,len(partial),None,E.check),len(data))
    @unittest.skipUnless(shutil.which('ffprobe'),'ffprobe no instalado')
    def test_ffprobe_real(self):
        p=self.p/'audio.wav'
        with wave.open(str(p),'wb') as w: w.setparams((1,2,8000,0,'NONE','not compressed')); w.writeframes(b'\0\0'*800)
        c=recovery.probe_media(p,self.out,'ffprobe',silent); self.assertTrue(self.read(c/'caso.json')['estructura_reconocida']); self.assertEqual(self.read(c/'ffprobe.json')['streams'][0]['codec_type'],'audio')
        bad=self.file('bad.mp4',b'garbage'); c=recovery.probe_media(bad,self.out,'ffprobe',silent); self.assertFalse(self.read(c/'caso.json')['estructura_reconocida'])
    @unittest.skipUnless(shutil.which('ffprobe') and shutil.which('ffmpeg'),'FFmpeg no instalado')
    def test_ffprobe_real_fragmented_mp4(self):
        p=self.p/'movie.mp4'; subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=32x32:r=5','-t','1','-c:v','mpeg4','-movflags','frag_keyframe+empty_moov','-y',str(p)],check=True,timeout=15)
        data=p.read_bytes(); case=E.carve_image(self.file('image',b'padding'+data+b'padding'),self.out,log=silent); candidates=list((case/'recuperados').glob('*.mp4')); self.assertTrue(candidates); c=recovery.probe_media(candidates[0],self.out,'ffprobe',silent); self.assertTrue(self.read(c/'caso.json')['estructura_reconocida'])
