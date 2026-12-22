"""Generate integer golden vectors and run Icarus SystemVerilog simulations."""
import math
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/"fpga/reference")]
from fixed_pfb import FixedFFT,FixedPFB,round_shift
from export_twiddles import export_twiddles
from fpga.synthesis.prepare_channelizer import write_audio_groups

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

def marine_frames(work,n):
    model=FixedPFB(n,compact=(n==256))
    export_twiddles(work/"marine_twiddle.mem",n)
    subprocess.run(["iverilog","-g2012","-s","tb_dynamic_fft_routes","-P",f"tb_dynamic_fft_routes.N={n}","-o",str(work/"dynamic_routes.vvp"),*[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))],str(ROOT/"fpga/testbench/tb_dynamic_fft_routes.sv")],check=True,cwd=work)
    subprocess.run(["vvp",str(work/"dynamic_routes.vvp")],check=True,cwd=work)
    rng_fft=np.random.default_rng(47)
    i,q=rng_fft.integers(-1000000,1000000,(2,n),dtype=np.int64)
    a,b=FixedFFT(n).transform(i,q)
    np.savetxt(work/"pipeline.txt",np.vstack((np.column_stack((i,q)),np.column_stack((a,b)))),fmt="%d")
    subprocess.run(["iverilog","-g2012","-s","tb_fft_pipeline","-P",f"tb_fft_pipeline.N={n}","-o",str(work/"pipeline.vvp"),*[str(ROOT/"fpga/rtl"/(m+".sv")) for m in ("pmw_fft_pipeline","pmw_fft_schedule","pmw_fft_butterfly")],str(ROOT/"fpga/testbench/tb_fft_pipeline.sv")],check=True,cwd=work)
    subprocess.run(["vvp",str(work/"pipeline.vvp")],check=True,cwd=work)
    banked_modules=("pmw_fft_banked","pmw_fft_schedule","pmw_fft_butterfly","pmw_fft_bank_address","pmw_fft_write_router","pmw_fft_banked_storage","pmw_fft_ram")
    subprocess.run(["iverilog","-g2012","-s","tb_fft_banked","-P",f"tb_fft_banked.N={n}","-o",str(work/"banked.vvp"),*[str(ROOT/"fpga/rtl"/(m+".sv")) for m in banked_modules],str(ROOT/"fpga/testbench/tb_fft_banked.sv")],check=True,cwd=work)
    subprocess.run(["vvp",str(work/"banked.vvp")],check=True,cwd=work)
    (work/"marine.mem").write_text("".join(f"{int(x)&65535:04x}\n" for x in model.h))
    if n==512:
        subprocess.run(["iverilog","-g2012","-s","tb_fft_banked","-P","tb_fft_banked.N=512",
                        "-P","tb_fft_banked.TIMING_PIPE=1","-o",str(work/"timed_banked.vvp"),
                        *[str(ROOT/"fpga/rtl"/(m+".sv")) for m in banked_modules],
                        str(ROOT/"fpga/testbench/tb_fft_banked.sv")],check=True,cwd=work)
        subprocess.run(["vvp",str(work/"timed_banked.vvp")],check=True,cwd=work)
        subprocess.run(["iverilog","-g2012","-s","tb_phase_row_width","-o",str(work/"phase_rows.vvp"),
                        *[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))],
                        str(ROOT/"fpga/testbench/tb_phase_row_width.sv")],check=True,cwd=work)
        subprocess.run(["vvp",str(work/"phase_rows.vvp")],check=True,cwd=work)
    plan=json.loads((ROOT/"config/marine_channels_candidate.json").read_text())
    bins=sorted(((c["frequency_hz"]-plan["lo_hz"])//25000)%n for c in plan["channels"])
    mask=sum(1<<b for b in bins)
    (work/"marine_params.vh").write_text(f"localparam integer PHASE_SHIFT={model.phase_shift}, MARINE_COUNT={len(bins)};\nlocalparam [N-1:0] MARINE_MASK={n}'h{mask:x};\n")
    rng=np.random.default_rng(46)
    with (work/"marine_frames.txt").open("w") as f:
        for frame in range(3):
            i,q=rng.integers(-1000,1000,(2,model.taps if frame==0 else model.hop),dtype=np.int64)
            _,a,b=model.push_integer((i+1j*q)/model.adc_scale)
            np.savetxt(f,np.column_stack((i,q)),fmt="%d")
            np.savetxt(f,np.column_stack((bins,a[0,bins],b[0,bins])),fmt="%d")
    modules=("pmw_channelizer_ref","pmw_fir_frontend","pmw_fir_mac","pmw_parallel_fir","pmw_iq_ring","pmw_frame_control","pmw_pfb_backend","pmw_fft_core","pmw_fft_butterfly","pmw_phase_scale")
    out=work/"marine.vvp"
    subprocess.run(["iverilog","-g2012","-I",str(work),"-s","tb_marine_frames","-P",f"tb_marine_frames.N={n}","-o",str(out),*[str(ROOT/"fpga/rtl"/(m+".sv")) for m in modules],str(ROOT/"fpga/testbench/tb_marine_frames.sv")],check=True,cwd=work)
    subprocess.run(["vvp",str(out)],check=True,cwd=work)

    stream_model=FixedPFB(n,compact=(n==256))
    rng=np.random.default_rng(48)
    i,q=rng.integers(-1000,1000,(2,stream_model.taps+39*stream_model.hop),dtype=np.int64)
    _,a,b=stream_model.push_integer((i+1j*q)/stream_model.adc_scale)
    np.savetxt(work/"stream_iq.txt",np.column_stack((i,q)),fmt="%d")
    with (work/"stream_expected.txt").open("w") as f:
        for frame in range(40):
            np.savetxt(f,np.column_stack((np.full(len(bins),frame*stream_model.hop),bins,a[frame,bins],b[frame,bins])),fmt="%d")
    stream_modules=tuple(dict.fromkeys(modules+banked_modules+("pmw_channelizer_stream","pmw_fft_pipeline")))
    out=work/"stream.vvp"
    subprocess.run(["iverilog","-g2012","-I",str(work),"-s","tb_marine_stream","-P",f"tb_marine_stream.N={n}","-o",str(out),*[str(ROOT/"fpga/rtl"/(m+".sv")) for m in stream_modules],str(ROOT/"fpga/testbench/tb_marine_stream.sv")],check=True,cwd=work)
    subprocess.run(["vvp",str(out)],check=True,cwd=work)

    digital_bins={((c["frequency_hz"]-plan["lo_hz"])//25000)%n for c in plan["channels"] if c["mode"] in ("AIS","DSC","AIS_AMRD","ASM","IQ")}
    digital_mask=sum(1<<b for b in digital_bins)
    digital_ids=sum(1<<idx for idx,b in enumerate(bins) if b in digital_bins)
    (work/"receiver_params.vh").write_text(f"localparam integer TEST_DIGITAL_COUNT={len(digital_bins)};\nlocalparam [N-1:0] TEST_DIGITAL_MASK={n}'h{digital_mask:x};\nlocalparam [MARINE_COUNT-1:0] TEST_DIGITAL_IDS={len(bins)}'h{digital_ids:x};\n")
    with (work/"digital_expected.txt").open("w") as f:
        for frame in range(40):
            for bidx in sorted(digital_bins):
                f.write(f"{frame*stream_model.hop} {bidx} {a[frame,bidx]} {b[frame,bidx]}\n")
    out=work/"receiver.vvp"
    subprocess.run(["iverilog","-g2012","-I",str(work),"-s","tb_receiver_core","-P",f"tb_receiver_core.N={n}","-o",str(out),*[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))],str(ROOT/"fpga/testbench/tb_receiver_core.sv")],check=True,cwd=work)
    subprocess.run(["vvp",str(out)],check=True,cwd=work)

def fm_vectors(work):
    rng=np.random.default_rng(49)
    prev={}
    with (work/"fm_input.txt").open("w") as fi, (work/"fm_expected.txt").open("w") as fo:
        for k in range(256):
            b=k%8
            f=(k//8)*4
            if k%31==0:
                f+=4
            i,q=map(int,rng.integers(-(1<<23),1<<23,2))
            if k%17==0:
                i=q=-(1<<23)
            good=b in prev and f-prev[b][0]==4
            _,pi,pq=prev.get(b,(0,0,0))
            d=i*pi+q*pq if good else 0
            c=q*pi-i*pq if good else 0
            fi.write(f"{b} {f} {i} {q}\n")
            fo.write(f"{b} {f} {int(good)} {d} {c} {i*i+q*q}\n")
            prev[b]=(f,i,q)

def phase_vectors(work):
    rng=np.random.default_rng(50)
    with (work/"phase_input.txt").open("w") as fi, (work/"phase_expected.txt").open("w") as fo:
        for k in range(256):
            theta=2*math.pi*k/256-math.pi
            amplitude=int(rng.integers(1<<32,1<<46))
            d,c=round(amplitude*math.cos(theta)),round(amplitude*math.sin(theta))
            if k%29==0:
                d=c=0
            good=int(k%13!=0 and (d!=0 or c!=0))
            phase=round(math.atan2(c,d)*(1<<22)/math.pi) if good else 0
            power=amplitude
            fi.write(f"{k%93} {k*128} {int(k%13!=0)} {d} {c} {power}\n")
            fo.write(f"{k%93} {k*128} {good} {phase} {power}\n")

def demod_vectors(work):
    phases=np.zeros(8)
    prev={}
    with (work/"demod_input.txt").open("w") as fi, (work/"demod_expected.txt").open("w") as fo:
        for k in range(1024):
            b=k%8
            f=(k//8)*4
            freq=6500*math.sin(2*math.pi*(300+170*b)*(k//8)/50000)
            phases[b]+=2*math.pi*freq/50000
            i,q=round(1000000*math.cos(phases[b])),round(1000000*math.sin(phases[b]))
            good=b in prev
            pi,pq=prev.get(b,(0,0))
            angle=math.atan2(q*pi-i*pq,i*pi+q*pq) if good else 0
            audio=max(-32768,min(32767,round(angle*32768*5/math.pi)))
            fi.write(f"{b} {f} {i} {q}\n")
            fo.write(f"{b} {f} {int(good)} {audio} {i*i+q*q}\n")
            prev[b]=(i,q)

def audio_vectors(work):
    from resampler import AudioResampler
    model=AudioResampler()
    coeff=np.zeros((8,65),dtype=np.int64)
    for phase in range(8):
        h=model.h[phase::8]
        coeff[phase,:len(h)]=np.rint(h*32768).astype(np.int64)
    (work/"audio.mem").write_text("".join(f"{int(x)&65535:04x}\n" for x in coeff.flat))
    write_audio_groups(work)
    rng=np.random.default_rng(51)
    states={}
    with (work/"audio_vectors.txt").open("w") as f, (work/"audio_mac_expected.txt").open("w") as fo:
        for k in range(4000):
            b=k%8
            frame=(k//8)*4+(4 if k>=2000 and b==3 else 0)
            pcm=int(rng.integers(-32768,32768))
            prior,tick,history=states.get(b,(-4,0,[]))
            gap=b in states and frame-prior!=4
            if gap:
                tick,history=0,[]
            output=tick<8
            value=0
            if output:
                samples=[pcm]+history
                acc=sum(x*int(c) for x,c in zip(samples,coeff[tick]))
                value=max(-32768,min(32767,((abs(acc)+16384)//32768)*(1 if acc>=0 else -1)))
            f.write(f"{b} {frame} {pcm} {int(output)} {int(gap)} {value}\n")
            if output:
                fo.write(f"{b} {frame} {value}\n")
            states[b]=(frame,tick+17 if output else tick-8,([pcm]+history)[:64])

def main():
    with tempfile.TemporaryDirectory() as work:
        work=Path(work)
        subprocess.run(["iverilog","-g2012","-s","tb_epoch_axil","-o",str(work/"epoch.vvp"),str(ROOT/"fpga/rtl/pmw_epoch_control.sv"),str(ROOT/"fpga/rtl/pmw_epoch_axil.sv"),str(ROOT/"fpga/testbench/tb_epoch_axil.sv")],check=True,cwd=work)
        subprocess.run(["vvp",str(work/"epoch.vvp")],check=True,cwd=work)
        subprocess.run(["iverilog","-g2012","-s","tb_route_epoch_axil","-o",str(work/"route_epoch.vvp"),str(ROOT/"fpga/rtl/pmw_epoch_control.sv"),str(ROOT/"fpga/rtl/pmw_epoch_axil.sv"),str(ROOT/"fpga/rtl/pmw_route_bank.sv"),str(ROOT/"fpga/testbench/tb_route_epoch_axil.sv")],check=True,cwd=work)
        subprocess.run(["vvp",str(work/"route_epoch.vvp")],check=True,cwd=work)
        subprocess.run(["iverilog","-g2012","-s","tb_epoch_reset_cdc","-o",str(work/"epoch_cdc.vvp"),str(ROOT/"fpga/rtl/pmw_epoch_reset_cdc.sv"),str(ROOT/"fpga/testbench/tb_epoch_reset_cdc.sv")],check=True,cwd=work)
        subprocess.run(["vvp",str(work/"epoch_cdc.vvp")],check=True,cwd=work)
        subprocess.run(["iverilog","-g2012","-s","pmw_receiver_controlled","-o",str(work/"controlled.vvp"),*[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))]],check=True,cwd=work)
        print("PASS controlled receiver elaboration",flush=True)
        # Canonical packed FIR fixture, isolated from other benches' files.
        from e2e import prepare
        fir_group_work=prepare(work/"packed_fir","standard",standard_capacity=30)
        (fir_group_work/"aux.mem").write_bytes((fir_group_work/"fir.mem").read_bytes())
        fir_group_sim=fir_group_work/"fir_rows.vvp"
        subprocess.run(["iverilog","-g2012","-s","tb_fir_packed_rows","-o",str(fir_group_sim),
                        *[str(ROOT/"fpga/rtl"/(name+".sv")) for name in
                          ("pmw_fir_frontend","pmw_fir_mac","pmw_parallel_fir","pmw_iq_ring","pmw_frame_control")],
                        str(ROOT/"fpga/testbench/tb_fir_packed_rows.sv")],check=True,cwd=fir_group_work)
        subprocess.run(["vvp",str(fir_group_sim)],check=True,cwd=fir_group_work)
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
        subprocess.run(["iverilog","-g2012","-s","tb_route_bank","-o",str(work/"route_bank.vvp"),str(ROOT/"fpga/rtl/pmw_route_bank.sv"),str(ROOT/"fpga/testbench/tb_route_bank.sv")],check=True,cwd=work)
        subprocess.run(["vvp",str(work/"route_bank.vvp")],check=True,cwd=work)
        audio_vectors(work)
        subprocess.run(["iverilog","-g2012","-s","tb_async_iq_fifo","-o",str(work/"cdc.vvp"),str(ROOT/"fpga/rtl/pmw_async_iq_fifo.sv"),str(ROOT/"fpga/testbench/tb_async_iq_fifo.sv")],check=True,cwd=work)
        subprocess.run(["vvp",str(work/"cdc.vvp")],check=True,cwd=work)
        subprocess.run(["iverilog","-g2012","-s","tb_receiver_cdc","-o",str(work/"receiver_cdc.vvp"),*[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))],str(ROOT/"fpga/testbench/tb_receiver_cdc.sv")],check=True,cwd=work)
        subprocess.run(["vvp",str(work/"receiver_cdc.vvp")],check=True,cwd=work)
        subprocess.run(["iverilog","-g2012","-s","tb_receiver_controlled","-o",str(work/"controlled_test.vvp"),*[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))],str(ROOT/"fpga/testbench/tb_receiver_controlled.sv")],check=True,cwd=work)
        subprocess.run(["vvp",str(work/"controlled_test.vvp")],check=True,cwd=work)
        fm_vectors(work)
        phase_vectors(work)
        demod_vectors(work)
        fft_vectors(work/"fft_vectors.txt")
        fir_vectors(work/"fir_vectors.txt")
        for name,rtl in (("fft","pmw_fft_butterfly"),("fft_butterfly_timing","pmw_fft_butterfly"),("fir","pmw_fir_mac"),("fir_mac_stream","pmw_fir_mac"),("phase_scheduler","pmw_phase_scheduler"),("parallel_fir","pmw_parallel_fir"),("iq_ring","pmw_iq_ring"),("frame_control","pmw_frame_control"),("fir_frontend","pmw_fir_frontend"),("phase_scale","pmw_phase_scale"),("fft_schedule","pmw_fft_schedule"),("bit_reverse","pmw_bit_reverse"),("fft_bank_address","pmw_fft_bank_address"),("fft_ram","pmw_fft_ram"),("iq_axis","pmw_iq_axis"),("dma_packetizer","pmw_dma_packetizer"),("dma_block_collect","pmw_dma_block_collect"),("iq_elastic","pmw_receiver_dma"),("pcm_ready_cut","pmw_receiver_dma"),("dma_compact_axis","pmw_dma_compact_axis"),("dma_compact_transport","pmw_dma_compact_transport"),("dma_standard_equiv","pmw_dma_compact_transport"),("dma_page_axis","pmw_dma_page_axis"),("fm_products","pmw_fm_products"),("fm_products_no_power","pmw_fm_products"),("fm_phase","pmw_fm_phase"),("fm_phase_folded","pmw_fm_phase"),("fm_demod","pmw_fm_demod"),("fm_gain_pipeline","pmw_fm_demod"),("audio_rate","pmw_audio_rate"),("audio_fir_ref","pmw_audio_fir_ref"),("audio_fir_mac","pmw_audio_fir_mac"),("audio_fir_mac_pipelined","pmw_audio_fir_mac"),("channel_index","pmw_channel_index"),("voice_pipeline","pmw_voice_pipeline"),("power_squelch","pmw_power_squelch"),("power_squelch_pipelined","pmw_power_squelch"),("fft_banked_storage","pmw_fft_banked_storage"),("fft_write_router","pmw_fft_write_router"),("fft_write_router_parallel","pmw_fft_write_router"),("fft_core","pmw_fft_core"),("pfb_backend","pmw_pfb_backend"),("channelizer_ref","pmw_channelizer_ref")):
            out=work/(name+".vvp")
            subprocess.run(["iverilog","-g2012","-s","tb_"+name,"-o",str(out),
                            str(ROOT/"fpga/rtl"/(rtl+".sv")),
                            *([str(ROOT/"fpga/rtl"/(m+".sv")) for m in ("pmw_dma_block_collect","pmw_dma_compact_axis")] if name in ("dma_compact_transport","dma_standard_equiv") else []),
                            *([str(ROOT/"fpga/rtl"/"pmw_dma_page_axis.sv")] if name=="dma_standard_equiv" else []),
                            *([str(ROOT/"fpga/rtl"/(m+".sv")) for m in ("pmw_fm_demod","pmw_fm_products","pmw_fm_phase","pmw_power_squelch","pmw_audio_fir_mac")] if name=="voice_pipeline" else []),
                            *([str(ROOT/"fpga/rtl"/(m+".sv")) for m in ("pmw_fm_products","pmw_fm_phase")] if name in ("fm_demod","fm_gain_pipeline") else []),
                            *([str(ROOT/"fpga/rtl"/"pmw_audio_fir_mac.sv")] if name=="fm_phase_folded" else []),
                            *([str(ROOT/"fpga/rtl/pmw_fft_ram.sv")] if name=="fft_banked_storage" else []),
                            *([str(ROOT/"fpga/rtl/pmw_fft_butterfly.sv")] if name in ("fft_core","pfb_backend") else []),
                            *([str(ROOT/"fpga/rtl/pmw_fir_mac.sv")] if name in ("parallel_fir","fir_frontend") else []),
                            *([str(ROOT/"fpga/rtl"/(m+".sv")) for m in ("pmw_iq_ring","pmw_frame_control","pmw_parallel_fir")] if name=="fir_frontend" else []),
                            *([str(ROOT/"fpga/rtl"/(m+".sv")) for m in ("pmw_fft_core","pmw_phase_scale")] if name=="pfb_backend" else []),
                            *([str(ROOT/"fpga/rtl"/(m+".sv")) for m in ("pmw_fir_frontend","pmw_fir_mac","pmw_parallel_fir","pmw_iq_ring","pmw_frame_control","pmw_pfb_backend","pmw_fft_core","pmw_fft_butterfly","pmw_phase_scale")] if name=="channelizer_ref" else []),
                            str(ROOT/"fpga/testbench"/("tb_"+name+".sv"))],check=True,cwd=work)
            subprocess.run(["vvp",str(out)],check=True,cwd=work)

        sys.path.insert(0,str(ROOT))
        from pmw.dma_compact import compact_records
        with (work/"compact_rtl.bin").open("rb") as stream:
            actual=list(compact_records(stream,128))
        expected=[(3,12,128*499,10000,100,19)]
        expected += [(1,12,((32+k)*25)//8*128,k-16,0,0) for k in range(32)]
        expected += [(2,90,(64+k)*128,k-16,1000-k,0) for k in range(32)]
        assert actual==expected, "RTL/software compact DMA mismatch"
        print("PASS compact RTL-to-Python binary compatibility",flush=True)

        with (work/"compact_transport.bin").open("rb") as stream:
            actual=list(compact_records(stream,128))
        expected=[]
        for ch in (0,2):
            expected += [(1,ch,(k*25)//8*128,ch*1000+k-64,0,0) for k in range(128)]
        for ch in (1,3):
            expected += [(2,ch,k*128,ch*1000+k,-ch*1000-k,0) for k in range(128)]
        expected += [(3,2*(k%2),(k//2*500+499)*128,1000+k,100,16 if k<2 else 19) for k in range(4)]
        assert sorted(actual)==sorted(expected), "combined compact transport values"
        for kind,ch in {(r[0],r[1]) for r in expected}:
            frames=[r[2] for r in actual if r[:2]==(kind,ch)]
            assert frames==sorted(set(frames)), "combined compact transport order"
        print("PASS compact transport RTL-to-Python 516 records",flush=True)

        from pmw.dma_pages import DMAPageReader
        import struct
        with (work/"dma_pages_rtl.bin").open("rb") as stream:
            reader=DMAPageReader(stream,page_bytes=64)
            assert reader.read(80)==struct.pack("<10Q",*range(10))
            try:
                reader.read(1)
            except ValueError:
                assert reader.failed
            else:
                raise AssertionError("fault page accepted")
        print("PASS DMA page RTL-to-Python fault rejection",flush=True)

        for n in (256,512):
            marine_frames(work,n)
            if n==512:
                from e2e import run_standard
                run_standard(work)
            else:
                from e2e import run as run_e2e
                run_e2e(work,n)
            profile="compact" if n==256 else "standard"
            generated=work/("synth_"+profile)
            subprocess.run([sys.executable,str(ROOT/"fpga/synthesis/prepare_channelizer.py"),str(generated),"--profile",profile],check=True)
            subprocess.run(["iverilog","-g2012","-I",str(generated),"-s","pmw_receiver_synth","-o",str(generated/"receiver.vvp"),*[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))],str(ROOT/"fpga/synthesis/pmw_receiver_synth.sv")],check=True,cwd=generated)
            subprocess.run(["iverilog","-g2012","-I",str(generated),"-s","pmw_receiver_cdc_synth","-o",str(generated/"receiver_cdc.vvp"),*[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))],str(ROOT/"fpga/synthesis/pmw_receiver_cdc_synth.sv")],check=True,cwd=generated)
            subprocess.run(["iverilog","-g2012","-I",str(generated),"-s","pmw_pluto_rx","-o",str(generated/"pluto_rx.vvp"),*[str(p) for p in sorted((ROOT/"fpga/rtl").glob("*.sv"))],str(ROOT/"fpga/synthesis/pmw_pluto_rx.sv")],check=True,cwd=generated)
            print("PASS Pluto profile wrapper elaboration "+profile,flush=True)
            print("PASS complete receiver and CDC wrapper elaboration "+profile,flush=True)

if __name__=="__main__":
    main()
