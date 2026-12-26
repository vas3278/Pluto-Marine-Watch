#!/bin/sh
set -eu
D=rt/platforms/radtel-tr880g
S="$D/tmr_ais_live.c $D/ais_dma_stream.c $D/ais_payload_stream.c $D/ais_preamble_block.c $D/time_sync.c $D/ais_smart.c $D/ais_mlse.c $D/ais_mlse_packet.c $D/ais_preamble.c $D/ais_scheduler.c $D/ais_decode.c $D/ais_model.c $D/navigation.c"
# GCC 12.2, all radio objects use native 32-bit enum ABI consistently.
# Exact recovered Pluto glibc2.25 libm required, avoids hypotf@GLIBC_2.35.
if [ "${1:-}" = arm ]; then
 : "${CROSS_ROOT:?compiler extracted root}" "${TARGET_ROOT:?recovered Pluto userland root}"
 export LD_LIBRARY_PATH="$CROSS_ROOT/usr/lib/x86_64-linux-gnu"
 "$CROSS_ROOT/usr/bin/arm-linux-gnueabihf-gcc-12" --sysroot="$CROSS_ROOT" -std=c11 -O3 -Wall -Wextra -Werror -mcpu=cortex-a9 -mfpu=vfpv3-d16 -mfloat-abi=hard -fPIC -shared -DRT_ML_SPS=4 -DRT_AIS_REPLAY_TEST -DPMW_AIS_TIMESTAMP_HOOK pmw_ais_rx.c $S -L"$TARGET_ROOT/lib" -Wl,-rpath-link,"$TARGET_ROOT/lib" -l:libm.so.6 -o libpmw_ais_rx.so
else
 cc -std=c11 -O3 -Wall -Wextra -Werror -fPIC -shared -DRT_ML_SPS=4 -DRT_AIS_REPLAY_TEST -DPMW_AIS_TIMESTAMP_HOOK pmw_ais_rx.c $S -lm -o libpmw_ais_rx_host.so
fi
