#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "${1:-}" = arm ];then
 : "${CROSS_ROOT:?extracted armhf compiler root}"
 export LD_LIBRARY_PATH="$CROSS_ROOT/usr/lib/x86_64-linux-gnu"
 "$CROSS_ROOT/usr/bin/arm-linux-gnueabihf-gcc-12" --sysroot="$CROSS_ROOT" -std=c11 -O3 -Wall -Wextra -Werror -mcpu=cortex-a9 -mfpu=vfpv3-d16 -mfloat-abi=hard -ffreestanding -fno-stack-protector -fPIC -shared -nostdlib -Wl,--no-undefined pmw_fm_sql.c -o "${2:-libpmw_fm_sql.so}"
else
 cc -std=c11 -O3 -Wall -Wextra -Werror -fPIC -shared pmw_fm_sql.c -o "${1:-libpmw_fm_sql_host.so}"
fi
