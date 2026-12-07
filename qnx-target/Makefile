# QNX SDP 8.0 Makefile for rt_workload (x86_64 QEMU & aarch64le Raspberry Pi 5)
# Usage:
#   source ~/qnx800/qnxsdp-env.sh
#   make ARCH=x86_64
#   make ARCH=aarch64le

ARCH ?= x86_64
ifeq ($(ARCH),aarch64le)
  QCC_VARIANT := gcc_ntoaarch64le
else
  QCC_VARIANT := gcc_ntox86_64
endif

CC      := qcc -V$(QCC_VARIANT)
CFLAGS  := -Wall -Wextra -O2 -std=c11
LDFLAGS := -lslog2
TARGET  := rt_workload_$(ARCH)

.PHONY: all clean

all: $(TARGET)

$(TARGET): rt_workload.c
	$(CC) $(CFLAGS) -o $@ $< $(LDFLAGS)

clean:
	rm -f rt_workload_x86_64 rt_workload_aarch64le
