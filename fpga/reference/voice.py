"""Independent power squelch and continuous PCM pre-roll for NFM only."""
from collections import deque
from dataclasses import dataclass
import math
import numpy as np
from channel_filter import ChannelFilter
from fm import FM
from resampler import AudioResampler

@dataclass(frozen=True)
class SquelchConfig:
    initial_noise_dbfs: float=-90.
    open_db: float=8.
    close_db: float=4.
    attack_blocks: int=3
    hang_blocks: int=50
    up_alpha: float=.02
    down_alpha: float=.1

    def __post_init__(self):
        if not (math.isfinite(self.initial_noise_dbfs) and 0<=self.close_db<self.open_db and
                math.isfinite(self.open_db) and isinstance(self.attack_blocks,int) and self.attack_blocks>=1 and
                isinstance(self.hang_blocks,int) and self.hang_blocks>=1 and
                0<self.up_alpha<=1 and 0<self.down_alpha<=1):
            raise ValueError("invalid squelch configuration")

class PowerSquelch:
    """10 ms update cadence. Freeze noise estimate during candidate/active signal."""
    def __init__(self,config=None):
        self.cfg=config or SquelchConfig()
        self.noise_dbfs=self.cfg.initial_noise_dbfs
        self.active=False
        self.attack=0
        self.quiet=0

    def step(self,power):
        if not math.isfinite(power) or power<0:
            raise ValueError("invalid power")
        c=self.cfg
        level=10*math.log10(max(power,1e-30))
        noise=self.noise_dbfs
        excess=level-noise
        transition=None
        if self.active:
            self.quiet=self.quiet+1 if excess<=c.close_db else 0
            if self.quiet>=c.hang_blocks:
                self.active=False
                self.quiet=0
                self.attack=0
                transition="end"
        elif excess>=c.open_db:
            self.attack+=1
            if self.attack>=c.attack_blocks:
                self.active=True
                self.quiet=0
                self.attack=0
                transition="start"
        else:
            self.attack=0
            if excess<=c.close_db and power>0:
                alpha=c.up_alpha if excess>0 else c.down_alpha
                self.noise_dbfs=noise+alpha*excess
        # Power above the estimated noise floor is a proxy, not calibrated SNR.
        return dict(signal_dbfs=level,noise_dbfs=noise,power_above_noise_db=excess,
                    active=self.active,transition=transition)

class VoiceChannel:
    """Receive-only NFM reference; outputs local events, not PMW1 frames yet."""
    block_size=500
    audio_block_size=160

    def __init__(self,profile="wide",deviation=5000,config=None,pre_roll_ms=1000):
        if not isinstance(pre_roll_ms,int) or pre_roll_ms<0 or pre_roll_ms%10:
            raise ValueError("pre-roll must be a nonnegative multiple of 10 ms")
        self.filter=ChannelFilter(profile)
        self.fm=FM(50000,deviation)
        self.resampler=AudioResampler()
        self.squelch=PowerSquelch(config)
        self.ring=deque(maxlen=pre_roll_ms//10)
        self.buffer=np.empty(0,complex)
        self.received=0
        self.processed=0
        self.event_number=0
        self.delay_channel_samples=self.filter.delay_samples+64.5+self.resampler.delay_input_samples

    def push(self,iq,start_index=None):
        if start_index is not None and start_index!=self.received:
            raise ValueError("IQ discontinuity; close incomplete event and create new epoch")
        x=np.asarray(iq,dtype=complex)
        if x.ndim!=1 or not np.all(np.isfinite(x)):
            raise ValueError("invalid IQ")
        self.received+=len(x)
        x=np.concatenate((self.buffer,x))
        count=len(x)//self.block_size
        events=[]
        for i in range(count):
            block=self.filter.push(x[i*self.block_size:(i+1)*self.block_size])
            was_active=self.squelch.active
            metric=self.squelch.step(float(np.mean(abs(block)**2)))
            audio=self.resampler.push(self.fm.push(block))
            if len(audio)!=self.audio_block_size:
                raise RuntimeError("audio block alignment failure")
            pcm=np.rint(np.clip(audio,-1,1)*32767).astype("<i2")
            start=self.processed//self.block_size*self.audio_block_size
            metric["audio_clipped_samples"]=int(np.count_nonzero(abs(audio)>1))
            if metric["transition"]=="start":
                self.event_number+=1
                first=self.ring[0][0] if self.ring else start
                events.append(dict(type="EVENT_START",event=self.event_number,
                                   audio_sample_index=first,confirm_channel_sample=self.processed,
                                   trigger_channel_sample=self.processed-(self.squelch.cfg.attack_blocks-1)*self.block_size,
                                   pre_roll_samples=start-first,sample_rate_hz=16000,
                                   delay_channel_samples=self.delay_channel_samples))
                for index,prior in self.ring:
                    events.append(dict(type="AUDIO",event=self.event_number,audio_sample_index=index,pcm=prior.copy()))
            if was_active or self.squelch.active:
                events.append(dict(type="AUDIO",event=self.event_number,audio_sample_index=start,pcm=pcm.copy(),metrics=metric))
            if metric["transition"]=="end":
                events.append(dict(type="EVENT_END",event=self.event_number,audio_sample_index=start+len(pcm)))
            self.ring.append((start,pcm))
            self.processed+=self.block_size
        self.buffer=x[count*self.block_size:].copy()
        return events
