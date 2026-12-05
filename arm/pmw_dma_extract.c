/* PMD1 page validator and stream extractor. Portable C99 reference.
 * stdin: fixed 8192-byte DMA pages; stdout: contiguous PMW2 records.
 * Does not own a DMA device; driver must monitor out-of-band fault status.
 * Never emit payload from an invalid page.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <inttypes.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

#define PAGE_BYTES 8192u
#define PAGE_MAGIC UINT64_C(0x0000000131444d50)

static uint64_t load_le64(const unsigned char *p)
{
    uint64_t result = 0;
    unsigned i;
    for (i = 0; i < 8; ++i)
        result |= (uint64_t)p[i] << (8u*i);
    return result;
}

int main(void)
{
    unsigned char page[PAGE_BYTES];
    uint64_t sequence = 0;
#ifdef _WIN32
    if (_setmode(_fileno(stdin), _O_BINARY) < 0 ||
        _setmode(_fileno(stdout), _O_BINARY) < 0) {
        perror("binary stream mode");
        return 2;
    }
#endif
    for (;;) {
        size_t used = 0;
        while (used < sizeof page) {
            size_t n = fread(page + used, 1, sizeof page - used, stdin);
            if (!n) {
                if (ferror(stdin)) { perror("DMA input"); return 2; }
                if (!used && feof(stdin)) {
                    if (fflush(stdout) != 0) { perror("output"); return 2; }
                    return 0;
                }
                fprintf(stderr, "short DMA page at %" PRIu64 "\n", sequence);
                return 3;
            }
            used += n;
        }
        if (load_le64(page) != PAGE_MAGIC ||
            load_le64(page + 8) != sequence ||
            load_le64(page + PAGE_BYTES - 8) != 0) {
            fprintf(stderr, "invalid DMA page at %" PRIu64 "\n", sequence);
            return 3;
        }
        if (fwrite(page + 16, 1, PAGE_BYTES - 24, stdout) != PAGE_BYTES - 24 ||
            fflush(stdout) != 0) {
            perror("PMW2 output");
            return 2;
        }
        ++sequence;
    }
}
