// SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
// SPDX-License-Identifier: GPL-2.0-only

// Headless bootstrap for the PICSimLab RISC-V QEMU shared-library ABI.
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

static void gpio(int p, int v) {}
static int i2c(uint8_t i, uint8_t a, uint16_t e) { return 0; }
static uint8_t spi(uint8_t i, uint16_t e) { return 0; }
static void uart(uint8_t i, uint8_t v) { if(i==0) write(2,&v,1); }
static void rmt(uint8_t i, uint32_t c, uint32_t v) {}
static short pins[64];
static struct {
    void (*write)(int,int), (*dir)(int,int);
    int (*bus)(uint8_t,uint8_t,uint16_t);
    uint8_t (*transfer)(uint8_t,uint16_t);
    void (*serial)(uint8_t,uint8_t);
    const short *map;
    void (*pulse)(uint8_t,uint32_t,uint32_t);
} cb = {gpio,gpio,i2c,spi,uart,pins,rmt};

#ifdef C3_REFERENCE
void adapter_prepare(void *);
void adapter_start(void);
#endif

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    void *lib=dlopen(argv[1], RTLD_NOW | RTLD_GLOBAL);
    if (!lib) { fprintf(stderr,"%s\n",dlerror()); return 1; }
    void (*setup)(void *)=dlsym(lib,"qemu_picsimlab_register_callbacks");
    void (*init)(int,char **,const char **)=dlsym(lib,"qemu_init");
    void (*run)(void)=dlsym(lib,"qemu_main_loop");
    if (!setup || !init || !run) return 2;
#ifdef C3_REFERENCE
    adapter_prepare(lib);
#endif
    setup(&cb);
    init(argc-1,argv+1,NULL);
#ifdef C3_REFERENCE
    adapter_start();
#endif
    fprintf(stderr,"guest initialized\n"); run();
}
