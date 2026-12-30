// Runs the cases that src/Probe.antt printed, on the numbers that AnTT gives, and writes what the card leaves. It compares nothing.
// usage: probe DIR. DIR has inputs.txt (for each set of numbers: N, then 8 N words), cases.txt (for each case: file, set, number of
// extra parameters, then two words for each) and the files of PTX. A kernel with .reqnctapercluster is launched in blocks as large as its .reqntid
// says, any other in one block. BLOCKS in the environment gives another number of blocks. It writes DIR/got.txt: 32 words for each thread of each case.
#include <cuda.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define DO(call) do { CUresult e = call; if (e) { const char* m = 0; cuGetErrorString(e, &m); printf("%s: %s: %s\n", name, #call, m); exit(2); } } while (0)
#define SETS 7
#define MOST 1024
int main(int n, char** v) {
  if (n != 2) return 2;
  const char* name = "start"; char path[4096];
  static unsigned in[SETS][8 * MOST], got[32 * MOST], count[SETS];
  snprintf(path, sizeof path, "%s/inputs.txt", v[1]); FILE* f = fopen(path, "r"); if (!f) return 2;
  for (int s = 0; s < SETS; s++) { if (fscanf(f, "%u", count + s) != 1) { if (s < 6) return 2; break; } if (count[s] > MOST) return 2; for (unsigned i = 0; i < 8 * count[s]; i++) if (fscanf(f, "%u", in[s] + i) != 1) return 2; }
  fclose(f);
  CUdevice d; CUcontext c; CUdeviceptr src, out, scratch;
  DO(cuInit(0)); DO(cuDeviceGet(&d, 0)); DO(cuCtxCreate(&c, 0, d));
  DO(cuMemAlloc(&src, 32 * MOST)); DO(cuMemAlloc(&out, 128 * MOST)); DO(cuMemAlloc(&scratch, 128 * MOST));
  snprintf(path, sizeof path, "%s/cases.txt", v[1]); f = fopen(path, "r"); if (!f) return 2;
  snprintf(path, sizeof path, "%s/got.txt", v[1]); FILE* g = fopen(path, "w"); if (!g) return 2;
  char file[256]; unsigned set, extra;
  while (fscanf(f, "%255s %u %u", file, &set, &extra) == 3) {
    static char text[1 << 20]; static unsigned long long value[64]; void* args[67] = {&src, &out, &scratch};
    if (set >= SETS || extra > 64) return 2;
    for (unsigned i = 0; i < extra; i++) { unsigned lo, hi; if (fscanf(f, "%u %u", &lo, &hi) != 2) return 2; value[i] = lo | (unsigned long long)hi << 32; args[3 + i] = value + i; }
    name = file;
    snprintf(path, sizeof path, "%s/%s", v[1], file); FILE* t = fopen(path, "rb"); if (!t) return 2; text[fread(text, 1, sizeof text - 1, t)] = 0; fclose(t);
    static char log[1 << 16]; CUjit_option o[] = {CU_JIT_ERROR_LOG_BUFFER, CU_JIT_ERROR_LOG_BUFFER_SIZE_BYTES}; void* val[] = {log, (void*)sizeof log};
    CUmodule m; CUfunction k; CUresult e = cuModuleLoadDataEx(&m, text, 2, o, val); if (e) { printf("%s: the driver refuses it: %s\n", file, log); exit(2); }
    DO(cuModuleGetFunction(&k, m, "probe"));
    DO(cuMemcpyHtoD(src, in[set], 32 * count[set])); DO(cuMemsetD32(out, 0, 32 * MOST)); DO(cuMemsetD32(scratch, 0, 32 * MOST));
    unsigned threads = count[set]; char* size = strstr(text, "\n.reqntid ");
    if (size && strstr(text, "\n.reqnctapercluster ")) threads = atoi(size + 10);
    if (!threads || count[set] % threads) return 2;
    unsigned blocks = getenv("BLOCKS") ? atoi(getenv("BLOCKS")) : count[set] / threads;
    DO(cuLaunchKernel(k, blocks, 1, 1, threads, 1, 1, 128 * count[set], 0, args, 0)); DO(cuCtxSynchronize());
    DO(cuMemcpyDtoH(got, out, 128 * count[set])); DO(cuModuleUnload(m));
    for (unsigned i = 0; i < 32 * count[set]; i++) fprintf(g, "%u\n", got[i]);
  }
  fclose(f); fclose(g); return 0; }
