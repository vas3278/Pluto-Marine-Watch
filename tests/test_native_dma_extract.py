"""Native extractor regression against the Python PMD1 reader."""
import io
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from pmw.dma_pages import DMAPageReader, PAGE_MAGIC, PAGE_BYTES

ROOT=Path(__file__).resolve().parents[1]
PAYLOAD=PAGE_BYTES-24

def page(seq, data, status=0, magic=PAGE_MAGIC):
    assert len(data)==PAYLOAD
    return struct.pack("<QQ",magic,seq)+data+struct.pack("<Q",status)

class NativeExtractorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc=shutil.which(os.environ.get("CC","cc")) or shutil.which("gcc")
        if not cc:
            if os.environ.get("PMW_REQUIRE_CC")=="1":
                raise RuntimeError("C compiler required")
            raise unittest.SkipTest("C compiler unavailable")
        cls.tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.exe=Path(cls.tmp.name)/("extract.exe" if os.name=="nt" else "extract")
        subprocess.run([cc,"-std=c99","-O2","-Wall","-Wextra","-Werror",
                        str(ROOT/"arm/pmw_dma_extract.c"),"-o",str(cls.exe)],check=True)

    def invoke(self,data):
        return subprocess.run([str(self.exe)],input=data,capture_output=True,timeout=10)

    def test_valid(self):
        chunks=[bytes((i+j)%256 for i in range(PAYLOAD)) for j in range(5)]
        raw=b"".join(page(j,p) for j,p in enumerate(chunks))
        reader=DMAPageReader(io.BytesIO(raw))
        expected=reader.read(len(chunks)*PAYLOAD)
        result=self.invoke(raw)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout,expected)
        self.assertEqual(expected,b"".join(chunks))
        self.assertEqual(self.invoke(b"").returncode,0)

    def test_reject_bad_page(self):
        data=bytes(PAYLOAD)
        good=page(0,data)
        for bad in (page(2,data),page(1,data,1),page(1,data,2),
                    page(1,data,magic=0),page(1,data)[:-1]):
            with self.subTest(bad=bad[:16]):
                result=self.invoke(good+bad)
                self.assertEqual(result.returncode,3)
                self.assertEqual(result.stdout,data)
                reader=DMAPageReader(io.BytesIO(good+bad))
                self.assertEqual(reader.read(PAYLOAD),data)
                with self.assertRaises(ValueError):
                    reader.read(1)
                with self.assertRaises(ValueError):
                    reader.read(1)

if __name__=="__main__":
    unittest.main()
