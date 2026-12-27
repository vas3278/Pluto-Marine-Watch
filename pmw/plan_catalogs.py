"""Receive-only candidate catalogues and explicit ready Standard/30 subsets."""
from .plan_preview import catalog

IARU="IARU Region 1 VHF Handbook v10.02 §§7.4/7.5/8.4: https://www.iaru-r1.org/wp-content/uploads/2024/11/VHF_Handbook_V10_02.pdf"
LPD="Midland G9 PRO technical specification, LPD69 433.075–434.775 MHz."
RIVER="СРС-305, руководство эксплуатации, табл. 1: https://navmarine.ru/wa-data/public/site/documents/navcom/srs_305_re_2.pdf#page=5 (каналы 300/336 МГц, назначения проверить по бассейну)."
RU="СРР, исторический справочник ГКРЧ: https://srr.ru/wp-content/uploads/2015/11/spravochnik.pdf#page=104; проверить актуальные местные назначения."


def row(f,label,mode="NFM",note="",pair=None):
    value=dict(frequency_hz=f,channel=label,mode=mode,note=note)
    if pair:value["pair"]=pair
    return value


def plan_rows():
    m=catalog(standard_capacity=30)
    marine=m["channels"]
    lpd=[row(433075000+i*25000,f"LPD{i+1:02d}") for i in range(69)]
    two=[]; classic=[]
    for i in range(16):
        f=145000000+i*12500
        label=f"R{i//2}"+("x" if i%2 else "")
        pair=[row(f,label+" IN",note="Вход ретранслятора, только приём",pair=label),
              row(f+600000,label+" OUT",note="Выход ретранслятора",pair=label)]
        two+=pair
        if not i%2:classic+=pair
    simplex=[row(f,f"V{(f-145000000)//12500:02d}","IQ" if f==145375000 else "NFM",
                 "Цифровой голос, IQ без декодера" if f==145375000 else "Контрольная частота; назначения зависят от региона")
             for f in range(145225000,145587501,12500)]
    two+=simplex+[row(144800000,"APRS","IQ","Только IQ, декодер не реализован")]
    classic += [r for r in simplex if 145250000<=r["frequency_hz"]<=145575000 and r["frequency_hz"]%25000==0]
    # The uppermost permitted operator choice is a repeater-segment boundary,
    # not an unconditional simplex allocation.
    uhf=[]; up_presets=[]
    s70=[row(f,f"U{(f-430000000)//12500:03d}","IQ" if f==433450000 else "NFM",
             "Цифровой голос, IQ без декодера" if f==433450000 else "FM monitor")
         for f in range(433400000,433575001,25000)]
    for tag,start,end,shift in (("RU1.6",433000000,433387500,1600000),
                                ("RU7.6",431050000,431825000,7600000),
                                ("R1-7.6 extension",431837500,431987500,7600000),
                                ("R1-2.0",432600000,432975000,2000000)):
        prim=[]
        for i,f in enumerate(range(start,end+1,12500 if tag!="R1-2.0" else 25000)):
            pair=tag+"-"+str(i+1)
            entries=[row(f,pair+" IN",note="Региональная пара; проверить назначение",pair=pair),
                     row(f+shift,pair+" OUT",note="Региональная пара; проверить назначение",pair=pair)]
            uhf+=entries
            if f%25000==0:prim.append(entries)
        # 22 paired routes plus eight contiguous simplex. No implicit rotation.
        for j in range(0,len(prim),11):
            # Keep complete pairs and use a fully populated overlapping last
            # preset when the same regional family has enough channels. Each
            # is an explicit static selection, never an automatic scan.
            start=max(0,min(j,len(prim)-11))
            chosen=[r for pair in prim[start:start+11] for r in pair]+s70
            up_presets.append((tag+" "+str(j//11+1),chosen))
    # Additional IARU 430/431 MHz national pair family (French/Benelux).
    for i,f in enumerate(range(430025000,430375001,12500)):
        pair="R1-430-"+str(i+1)
        uhf.extend([row(f,pair+" OUT",note="Национальный вариант IARU",pair=pair),
                    row(f+1600000,pair+" IN",note="Национальный вариант IARU",pair=pair)])
    # Same frequency can participate in more than one regional pair. Keep
    # catalogue variants visible; selected routes must be physically unique.
    uhf+=s70
    river300=[row(f*1000,f"ВВП {ch}") for ch,f in [(41,300025),(2,300050),(42,300075),(3,300100),(43,300125),(4,300150),(5,300200)]]
    river336=[row(f*1000,f"ВВП {ch}") for ch,f in [(61,336025),(22,336050),(62,336075),(23,336100),(63,336125),(24,336150),(64,336175),(25,336200),(65,336225)]]
    for i,ch in enumerate((6,46,7,47,8,48,9,49,10,50,11)):
        river300.append(row(300250000+i*25000,f"ВВП {ch} судно",pair=str(ch)))
        river336.append(row(336250000+i*25000,f"ВВП {ch} берег",pair=str(ch)))
    groups=[
      ("marine","Marine",marine,"Морской каталог из текущего проекта", [("Marine заводской",sorted([r for r in marine if r["factory_priority"] is not None],key=lambda r:r["factory_priority"]))]),
      ("lpd","LPD 69",lpd,LPD,[(f"LPD {i+1:02d}–{min(i+30,69):02d}",lpd[i:i+30]) for i in (0,30,60)]),
      ("ham2","HAM 2 м",two,IARU,[("HAM 2 м · 30",classic)]),
      ("ham70","HAM 70 см",uhf,IARU+" "+RU,up_presets),
      ("river","Речной 300/336",river300+river336,RIVER+" Раздельные планы: обе полосы одновременно не помещаются.",[("Речной 300 МГц",river300),("Речной 336 МГц",river336)]),
    ]
    return [dict(id=id,name=name,source=source,channels=rows,presets=[dict(name=n,channels=[{k:r[k] for k in ("channel","frequency_hz","mode")} for r in rs],**({"lo_hz":159025000} if id=="marine" else {})) for n,rs in presets]) for id,name,rows,source,presets in groups]
