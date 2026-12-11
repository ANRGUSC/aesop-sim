// SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
// SPDX-License-Identifier: GPL-2.0-only

// Experimental adapter for the hash-pinned Linux x86-64 PICSimLab library.
// The loader exports the MMIO registration symbol so the C3 Wi-Fi region can
// retain its existing operations except for the action-frame DMA submit path.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

typedef void (*write_fn)(void *, uint64_t, uint64_t, unsigned);
struct ops {
    void *read;
    write_fn write;
    void *read_attrs, *write_attrs;
    int endian;
    struct {unsigned min,max; bool unaligned; void *accepts;} valid;
    struct {unsigned min,max; bool unaligned;} impl;
};
static struct ops replacement;
static write_fn stock_write;
static void *device, *library;
static FILE *events, *commands;
static uint32_t generation, pending;
static uint64_t tick, quantum;
static void (*read_mem)(uint64_t, void *, uint64_t, bool);
static void (*status)(uint32_t);
static void (*interrupt_tx)(void *);
static void (*receive)(void *, void *, int, int);
static int64_t (*now)(int);
static void (*arm)(void *, int64_t);
static uint64_t timer_storage[16];
static unsigned char *channel;
// This release also calls the C library RNG from its peripheral models.
// A private per-node stream makes their fixture inputs repeatable.
static uint32_t rng=1;
void srand(unsigned ignored) {}
int rand(void) {
    rng=1664525u*rng+1013904223u;
    return (int)(rng>>1);
}

static void fail(const char *reason) { fprintf(stderr,"adapter: %s\n",reason); exit(3); }
static void *symbol(const char *name) {
    void *p = dlsym(library,name);
    if (!p) fail(name);
    return p;
}
static void submit(void *opaque, uint64_t reg, uint64_t value, unsigned width) {
    if (reg==0xd08 && (value & 0xc0000000)) {
        uint32_t desc = 0x3fc00000 | (value & 0xfffff), words[3];
        read_mem(desc,words,sizeof(words),false);
        unsigned length=(words[0]>>12)&4095;
        unsigned char bytes[2340];
        if (length>=24 && length<=sizeof(bytes)) {
            read_mem(words[1],bytes,length,false);
            if (bytes[0]==0xd0) {
                if (pending) fail("overlapping descriptors");
                pending=++generation;
                fprintf(events,"TX %u %lld %08x %08x %u ",pending,(long long)now(1),desc,words[1],*channel);
                for (unsigned i=0;i<length;i++) fprintf(events,"%02x",bytes[i]);
                fputc('\n',events);
                return;
            }
        }
    }
    stock_write(opaque,reg,value,width);
}
void memory_region_init_io(void *mr,void *owner,const struct ops *ops,void *opaque,
                           const char *name,uint64_t size) {
    typedef void (*init_fn)(void *,void *,const struct ops *,void *,const char *,uint64_t);
    if (name && !strcmp(name,"esp32_wifi")) {
        if (device) fail("multiple Wi-Fi regions");
        device=opaque;
        replacement=*ops;
        stock_write=ops->write;
        replacement.write=submit;
        ops=&replacement;
    }
    ((init_fn)symbol("memory_region_init_io"))(mr,owner,ops,opaque,name,size);
}

static void barrier(void *unused) {
    fprintf(events,"B %llu %lld\n",(unsigned long long)tick,(long long)now(1));
    fflush(events);
    char line[5200];
    while (fgets(line,sizeof(line),commands)) {
        if (!strcmp(line,"GO\n")) {
            tick+=quantum;
            arm(timer_storage,tick);
            return;
        }
        if (!strcmp(line,"END\n")) _exit(0);
        unsigned id,ok;
        if (sscanf(line,"ENDTX %u %u",&id,&ok)==2) {
            if (!pending || pending!=id || ok>1) fail("stale completion");
            pending=0;
            status(ok?0:0x2300);
            interrupt_tx(device);
            fprintf(events,"IRQ %u %u %lld\n",id,ok,(long long)now(1));
        } else if (!strncmp(line,"RX ",3)) {
            unsigned char frame[2344]={0};
            size_t len=strcspn(line+3,"\n")/2;
            if (!device || len<24 || len>2340) fail("bad RX length");
            for (size_t i=0;i<len;i++) {
                unsigned v;
                if (sscanf(line+3+2*i,"%2x",&v)!=1) fail("bad RX bytes");
                frame[i]=v;
            }
            receive(device,frame,len+4,-48);
        } else fail("unknown coordinator message");
    }
    fail("lost coordinator");
}
void adapter_prepare(void *lib) {
    library=lib;
    int fd=atoi(getenv("C3_FD"));
    commands=fdopen(fd,"r"); events=fdopen(dup(fd),"w");
    rng=(uint32_t)strtoul(getenv("C3_SEED"),NULL,10);
    quantum=strtoull(getenv("C3_TICK_NS"),NULL,10);
    read_mem=symbol("cpu_physical_memory_rw"); status=symbol("Esp32_WLAN_Set_Packet_Status");
    interrupt_tx=symbol("Esp32_WLAN_frame_delivered"); receive=symbol("Esp32_sendFrame");
    now=symbol("qemu_clock_get_ns"); arm=symbol("timer_mod"); channel=symbol("esp32_wifi_channel");
}
void adapter_start(void) {
    if (!device) fail("Wi-Fi region unavailable");
    typedef void (*init_fn)(void *,void *,int,int,int,void (*)(void *),void *);
    ((init_fn)symbol("timer_init_full"))(timer_storage,NULL,1,1,0,barrier,NULL);
    tick=0;
    arm(timer_storage,0);
}

// With the runner's PC filter, QEMU invokes this at the sample send callback.
// Preserve the regular CPU log and annotate the callback with its descriptor.
void cpu_dump_state(void *cpu, FILE *file, int flags) {
    typedef void (*dump_fn)(void *,FILE *,int);
    ((dump_fn)symbol("cpu_dump_state"))(cpu,file,flags);
    fprintf(file,"C3_TRACE descriptor=%u ns=%lld\n",generation,(long long)now(1));
}
