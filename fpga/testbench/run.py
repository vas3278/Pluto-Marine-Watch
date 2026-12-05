"""Generate integer golden vectors and run Icarus SystemVerilog simulations."""
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"fpga/reference"))
from fixed_pfb import FixedFFT,round_shift
from export_twiddles import export_twiddles

def fft_vectors(path):
    rng=np.random.default_rng(42)
    model=FixedFFT(512)
    with path.open("w") as f:
        for index in range(1200):
            valid=int(index%11!=0)
            a,b,c,d=map(int,rng.integers(-(1<<23),1<<23,4))
            if index%13==0:
                a,b,c,d=(8388607,-8388608,8388607,-8388608)
            angle=2*math.pi*(index%512)/512
            wr,wi=map(int,model.twiddle(angle))
            tr,ti=model.multiply(np.int64(c),np.int64(d),np.int64(wr),np.int64(wi))
            values=round_shift(np.array([a+tr,b+ti,a-tr,b-ti],dtype=np.int64),1)
            model.saturations=0
            result=model.sat(values)
            row=[valid,a,b,c,d,wr,wi,*map(int,result),model.saturations]
            f.write(" ".join(map(str,row))+"\n")

def fir_vectors(path):
    rng=np.random.default_rng(43)
    with path.open("w") as f:
        for length in (1,8,16,128,8192)*4:
            si=sq=0
            for j in range(length):
                if j%7==0:
                    f.write("0 0 0 0 0 0 0 0\n")
                a,b,c=map(int,rng.integers(-32768,32768,3))
                if length==8192:
                    a,b,c=-32768,32767,-32768
                si+=a*c;sq+=b*c
                f.write(f"1 {int(j==0)} {int(j==length-1)} {a} {b} {c} {si} {sq}\n")

def main():
    with tempfile.TemporaryDirectory() as work:
        work=Path(work)
        (work/"frontend.mem").write_text("0001\n"*64)
        export_twiddles(work/"twiddle.mem",256)
        rng=np.random.default_rng(45)
        i,q=rng.integers(-1000000,1000000,(2,256),dtype=np.int64)
        a,b=FixedFFT(256).transform(i,q)
        np.savetxt(work/"fft_frame.txt",np.vstack((np.column_stack((i,q)),np.column_stack((a,b)))),fmt="%d")
        (work/"channelizer.mem").write_text("0001\n"*4096)
        i,q=rng.integers(-1000,1000,(2,4096),dtype=np.int64)
        a,b=FixedFFT(256).transform(i.reshape(16,256).sum(axis=0),q.reshape(16,256).sum(axis=0))
        np.savetxt(work/"channelizer.txt",np.vstack((np.column_stack((i,q)),np.column_stack((a,b)))),fmt="%d")
        fft_vectors(work/"fft_vectors.txt")
        fir_vectors(work/"fir_vectors.txt")
        for name,rtl in (("fft","pmw_fft_butterfly"),("fir","pmw_fir_mac"),("phase_scheduler","pmw_phase_scheduler"),("parallel_fir","pmw_parallel_fir"),("iq_ring","pmw_iq_ring"),("frame_control","pmw_frame_control"),("fir_frontend","pmw_fir_frontend"),("phase_scale","pmw_phase_scale"),("fft_schedule","pmw_fft_schedule"),("bit_reverse","pmw_bit_reverse"),("fft_bank_address","pmw_fft_bank_address"),("fft_ram","pmw_fft_ram"),("fft_write_router","pmw_fft_write_router"),("fft_core","pmw_fft_core"),("pfb_backend","pmw_pfb_backend"),("channelizer_ref","pmw_channelizer_ref")):
            out=work/(name+".vvp")
            subprocess.run(["iverilog","-g2012","-s","tb_"+name,"-o",str(out),
                            str(ROOT/"fpga/rtl"/(rtl+".sv")),
                            *([str(ROOT/"fpga/rtl/pmw_fft_butterfly.sv")] if name in ("fft_core","pfb_backend") else []),
                            *([str(ROOT/"fpga/rtl/pmw_fir_mac.sv")] if name in ("parallel_fir","fir_frontend") else []),
                            *([str(ROOT/"fpga/rtl"/(m+".sv")) for m in ("pmw_iq_ring","pmw_frame_control","pmw_parallel_fir")] if name=="fir_frontend" else []),
                            *([str(ROOT/"fpga/rtl"/(m+".sv")) for m in ("pmw_fft_core","pmw_phase_scale")] if name=="pfb_backend" else []),
                            *([str(ROOT/"fpga/rtl"/(m+".sv")) for m in ("pmw_fir_frontend","pmw_fir_mac","pmw_parallel_fir","pmw_iq_ring","pmw_frame_control","pmw_pfb_backend","pmw_fft_core","pmw_fft_butterfly","pmw_phase_scale")] if name=="channelizer_ref" else []),
                            str(ROOT/"fpga/testbench"/("tb_"+name+".sv"))],check=True,cwd=work)
            subprocess.run(["vvp",str(out)],check=True,cwd=work)

if __name__=="__main__":
    main()
