// Runs the tests that a card does on itself, see self.sh. usage: self DIR FIRST COUNT short|long, for COUNT tests from number FIRST on; or self alone, which prints the card's target.
// DIR has basic.ptx with inputs.txt and wanted.txt, and list.txt: for each test the first line in doubt and how many there are, how many words a result has, the rounds of a launch, TIMES and STEP
// of the short run and of the long one, what its inputs are, "|" and its name. It is launched TIMES times, time k from the input of number k * STEP on. Its kernels are N.tested and N.compared, N from 0: the machine code in .cubin if it is there, else the text in .ptx, of which the driver
// makes machine code. machine.txt has a line about the machine code of each. It exits 0 only if all COUNT tests ran, every common word is 0, changed bits are noticed in each test, and, if FIRST
// is 0, every word of basic.ptx is the wanted one.
#include <cuda.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#define DO(call) do { CUresult e = call; if (e) { const char* m = 0; cuGetErrorString(e, &m); printf("%s: %s\n", #call, m); exit(2); } } while (0)
#define WORDS (1u << 28)
static const char* dir;
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static CUmodule m;
static CUfunction load(const char* file, const char* name) {
  static char text[1 << 20], log[1 << 16]; char path[4096]; CUfunction f;
  snprintf(path, sizeof path, "%s/%s.cubin", dir, file); FILE* t = fopen(path, "rb");
  if (!t) { snprintf(path, sizeof path, "%s/%s.ptx", dir, file); t = fopen(path, "rb"); }
  if (!t) { printf("no %s\n", path); exit(2); }
  text[fread(text, 1, sizeof text - 1, t)] = 0; fclose(t);
  CUjit_option o[] = {CU_JIT_ERROR_LOG_BUFFER, CU_JIT_ERROR_LOG_BUFFER_SIZE_BYTES}; void* v[] = {log, (void*)sizeof log};
  if (cuModuleLoadDataEx(&m, text, 2, o, v)) { printf("%s: the driver refuses it: %s\n", file, log); exit(2); }
  DO(cuModuleGetFunction(&f, m, name)); return f;
}
static unsigned* numbers(const char* file, unsigned* n) {
  static char path[4096]; unsigned* x = malloc(4 << 16); snprintf(path, sizeof path, "%s/%s", dir, file); FILE* f = fopen(path, "r"); if (!f || !x) exit(2);
  for (*n = 0; *n < 1 << 16 && fscanf(f, "%u", x + *n) == 1; ++*n) {} fclose(f); return x;
}
static CUdeviceptr results, word;
static void launch(CUfunction f, unsigned base) { void* a[] = {&results, &word, &base}; DO(cuLaunchKernel(f, 1024, 1, 1, 256, 1, 1, 0, 0, a, 0)); DO(cuCtxSynchronize()); }
static unsigned common(void) { unsigned w; DO(cuMemcpyDtoH(&w, word, 4)); return w; }

int main(int n, char** v) {
  int failed = 0, major, minor; CUdevice d; CUcontext c; char name[80];
  DO(cuInit(0)); DO(cuDeviceGet(&d, 0));
  if (n == 1) { DO(cuDeviceGetAttribute(&major, CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR, d)); DO(cuDeviceGetAttribute(&minor, CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR, d)); printf("sm_%d%d\n", major, minor); return 0; }
  if (n != 5 || (strcmp(v[4], "short") && strcmp(v[4], "long"))) return 2;
  int is_long = !strcmp(v[4], "long");
  int from = atoi(v[2]), end = from + atoi(v[3]); dir = v[1]; if (from < 0 || end <= from) return 2; DO(cuDeviceGetName(name, sizeof name, d)); DO(cuCtxCreate(&c, 0, d)); if (!from) printf("%s\n", name);

  if (!from) {
  // The basic instructions: 4 words in and 70 words out for each thread.
  unsigned in_n, want_n, bad = 0; unsigned *in = numbers("inputs.txt", &in_n), *want = numbers("wanted.txt", &want_n), *got = calloc(want_n, 4);
  if (!in_n || in_n % 4 || want_n != in_n / 4 * 70) { printf("BASIC: %u words in, %u wanted\n", in_n, want_n); return 2; }
  CUdeviceptr src, out; DO(cuMemAlloc(&src, 4 * in_n)); DO(cuMemAlloc(&out, 4 * want_n)); DO(cuMemcpyHtoD(src, in, 4 * in_n)); DO(cuMemsetD32(out, 0xdeadbeef, want_n));
  void* a[] = {&src, &out}; DO(cuLaunchKernel(load("basic", "basic"), 1, 1, 1, in_n / 4, 1, 1, 0, 0, a, 0)); DO(cuCtxSynchronize()); DO(cuMemcpyDtoH(got, out, 4 * want_n));
  for (unsigned i = 0; i < want_n; i++) if (got[i] != want[i] && !bad++) printf("  thread %u, place %u: %u, wanted %u\n", i / 70, i % 70, got[i], want[i]);
  failed |= bad != 0;
  printf("  and, or, xor, not, selp   by assumption Each_bit: %u inputs, %s\n  shl, shr by 0 to 31       by assumption Linear: 33 of these inputs\n  setp.ne with 0            by assumption Noticed: 33 of these inputs\n", in_n / 4, bad ? "DIFFER" : "0 differ");

  printf("  From here on by assumption Spares, and that all other lines do what PTX says; \"every number\" and \"every pair\" also by assumption Steady,\n  that in this kernel equal operands give equal results at every time, in every block and thread.\n");
  DO(cuMemFree(src)); DO(cuMemFree(out));
  }
  // The driver's addresses are as the theorem wants them (`Given` in src/Frame.antt).
  DO(cuMemAlloc(&results, 4ull * WORDS)); DO(cuMemAlloc(&word, 4));
  if (results % 4 || word % 4 || !(results + 4ull * WORDS <= word || word + 4 <= results)) return 2;
  char line[16384], machine[16384], path[4096]; snprintf(path, sizeof path, "%s/list.txt", dir); FILE* list = fopen(path, "r");
  snprintf(path, sizeof path, "%s/machine.txt", dir); FILE* seen = fopen(path, "r"); if (!list || !seen) return 2;
  int tests = 0, wrong = 0, blind = 0; double all = now();
  for (; tests < end && fgets(line, sizeof line, list) && fgets(machine, sizeof machine, seen); tests++) {
    if (tests < from) continue;
    char file[64], says[256], op[16384]; unsigned doubt, lines, words, rounds, plan[4]; CUmodule its, other;
    if (sscanf(line, "%u %u %u %u %u %u %u %u %255[^|]| %16383[^\n]", &doubt, &lines, &words, &rounds, plan, plan + 1, plan + 2, plan + 3, says, op) != 10) { printf("LIST: %s", line); return 2; }
    says[strlen(says) - 1] = 0;
    // Of a long list of lines the names of all, each once, and the last lines in full.
    if (strlen(op) > 200) {
      static char all_[16384 + 256]; char* tail = strstr(op + strlen(op) - 120, "; "); size_t w_ = 0;
      for (char* i = op; i; i = strstr(i, "; "), i = i ? i + 2 : 0) {
        size_t k = strcspn(i, " ;"); int known = 0;
        for (char* j = op; j < i && !known; j = strstr(j, "; ") + 2) known = strcspn(j, " ;") == k && !strncmp(i, j, k);
        if (!known) { memcpy(all_ + w_, i, k); w_ += k; all_[w_++] = ' '; }
      }
      snprintf(all_ + w_, 256, ".. %s", tail ? tail + 2 : ""); strcpy(op, all_);
    }
    // Word k of a result lies 2^26 words after word k - 1.
    unsigned times = plan[2 * is_long], step = plan[2 * is_long + 1], inputs = rounds << 18, used = inputs + ((words - 1) << 26); if (!times || !words || inputs > WORDS || used > WORDS || (words > 1 && rounds > 256)) return 2;
    snprintf(file, sizeof file, "%d.tested", tests); CUfunction f = load(file, "frame"); its = m;
    snprintf(file, sizeof file, "%d.compared", tests); CUfunction g = load(file, "frame"); other = m;
    if (!tests && strcmp(op, "mov.b32")) { printf("LIST: mov.b32 has to be the first\n"); return 2; }
    DO(cuMemsetD32(word, 0, 1));
    double t = now();
    for (unsigned k = 0; k < times; k++) {
      // No word of the time before is left. What lies there first is another number each time.
      DO(cuMemsetD32(results, 0xdeadbeef + k, used));
      launch(f, k * step);
      if (!tests && !is_long) {  // The frame itself: after a copy each word is the number of its input. The host looks at all of them.
        static unsigned w[1 << 22];
        for (unsigned i = 0; i < WORDS; i += 1 << 22) {
          unsigned diff = 0; DO(cuMemcpyDtoH(w, results + 4ull * i, sizeof w));
          for (unsigned j = 0; j < 1 << 22; j++) diff |= w[j] ^ (k * step + i + j);
          if (diff) { printf("  THE FRAME: a word of time %u is not the number of its input\n", k); failed = 1; }
        }
      }
      launch(g, k * step);
    }
    unsigned w = common(); wrong += w != 0;
    // Does the second kernel compare? Bit j of a result is changed in a thread of lane j, for all 32: just these bits have to be in the common word. So for each word of a result.
    unsigned noticed = ~0u;
    for (unsigned k = 0; k < words; k++) for (int back = 0; back < 2; back++) {
      for (unsigned j = 0; j < 32; j++) {
        CUdeviceptr at = results + 4ull * ((k << 26) + (j * 2654435u + tests * 40503u) % (inputs / 32) * 32 + j); unsigned x;
        DO(cuMemcpyDtoH(&x, at, 4)); x ^= 1u << j; DO(cuMemcpyHtoD(at, &x, 4));
      }
      if (!back) { DO(cuMemsetD32(word, 0, 1)); launch(g, (times - 1) * step); noticed &= common(); }
    }
    blind += noticed != ~0u;
    char many[40] = ""; if (!strncmp(says, "not all", 7)) snprintf(many, sizeof many, "%llu of them, ", (unsigned long long)times * inputs);
    printf("  %-38s %s: %s%s%08x, %.2f s; ", op, says, many, w ? "DIFFERENT BITS " : "bits that differ: ", w, now() - t);
    if (noticed != ~0u) printf("CHANGED BITS NOT NOTICED %08x; ", ~noticed);
    printf("machine code: %s", machine);
    DO(cuModuleUnload(its)); DO(cuModuleUnload(other));
  }
  fclose(list); fclose(seen); if (tests != end) { printf("LIST: %d tests, and not %d\n", tests, end); return 2; }
  printf("  tests %d to %d: %d differ; changed bits are noticed in %d of %d; %.2f s\n", from, tests - 1, wrong, end - from - blind, end - from, now() - all);
  return failed || wrong || blind;
}
