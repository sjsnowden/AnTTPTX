// Runs the kernels that src/Probe/Marks/Order.antt printed. usage: order DIR LAUNCHES. DIR has names.txt (a case name a line) and N.ptx.
// For each case it prints what the second warp saw over all launches. Exit 1 if a case whose name begins with "sync" saw what the
// memory model forbids: the flag B new and the data A old (with a barrier: either of them old).
// Exit 1 too if the case "control", which writes the flag first, saw no old data.
#include <cuda.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define DO(call) do { CUresult e = call; if (e) { const char* m = 0; cuGetErrorString(e, &m); printf("%s: %s: %s\n", name, #call, m); exit(2); } } while (0)
#define BLOCKS 512
#define PAIRS (BLOCKS * 32)
#define RESULTS 4194304
int main(int n, char** v) {
  if (n != 3) return 2;
  int launches = atoi(v[2]), bad = 0;
  char path[4096], name[256] = "start";
  static unsigned got[2 * PAIRS];
  CUdevice d; CUcontext c; CUdeviceptr mem;
  DO(cuInit(0)); DO(cuDeviceGet(&d, 0)); DO(cuCtxCreate(&c, 0, d));
  DO(cuMemAlloc(&mem, RESULTS + 8 * PAIRS));
  snprintf(path, sizeof path, "%s/names.txt", v[1]); FILE* f = fopen(path, "r"); if (!f) return 2;
  for (int i = 0; fgets(name, sizeof name, f); i++) {
    name[strcspn(name, "\n")] = 0;
    static char text[1 << 20]; static char log[1 << 16];
    snprintf(path, sizeof path, "%s/%d.ptx", v[1], i); FILE* t = fopen(path, "rb"); if (!t) return 2; text[fread(text, 1, sizeof text - 1, t)] = 0; fclose(t);
    CUjit_option o[] = {CU_JIT_ERROR_LOG_BUFFER, CU_JIT_ERROR_LOG_BUFFER_SIZE_BYTES}; void* val[] = {log, (void*)sizeof log};
    CUmodule m; CUfunction k; if (cuModuleLoadDataEx(&m, text, 2, o, val)) { printf("%s: the driver refuses it: %s\n", name, log); return 2; }
    DO(cuModuleGetFunction(&k, m, "order"));
    DO(cuMemsetD32(mem, 0, (RESULTS + 8 * PAIRS) / 4));
    long both = 0, stale = 0, unseen = 0;
    for (unsigned run = 1; run <= (unsigned)launches; run++) {
      void* args[] = {&mem, &run};
      DO(cuLaunchKernel(k, BLOCKS, 1, 1, 64, 1, 1, 8192, 0, args, 0)); DO(cuCtxSynchronize());
      DO(cuMemcpyDtoH(got, mem + RESULTS, sizeof got));
      for (int p = 0; p < PAIRS; p++) {
        int flag = got[2 * p] == run, data = got[2 * p + 1] == run;
        if (flag && data) both++; else if (flag) stale++; else unseen++;
      }
    }
    int barrier = strstr(name, " bar") != 0;
    long forbidden = barrier ? stale + unseen : stale;
    printf("  %-30s %ld pairs: %ld both new, %ld flag new and data old, %ld flag not seen\n", name, (long)launches * PAIRS, both, stale, unseen);
    if (!strncmp(name, "sync", 4) && forbidden) { printf("  FORBIDDEN by the memory model: %s, %ld times\n", name, forbidden); bad = 1; }
    if (!strncmp(name, "control", 7) && !stale) { printf("  THE TEST SEES NOTHING: %s saw no old data\n", name); bad = 1; }
    DO(cuModuleUnload(m));
  }
  fclose(f); return bad; }
