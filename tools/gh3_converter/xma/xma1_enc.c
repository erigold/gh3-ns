#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "xma_encode.h"

/* Minimal WAV (PCM16) -> XMA1 encoder CLI using Onyx's GPL-3.0 xma_encode.c.
 * Usage: xma1_enc <in.wav> <out.xma1bin> <out.meta.json> [quality]
 */
static uint16_t rd16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static uint32_t rd32(const uint8_t *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "Usage: %s <in.wav> <out.bin> <out.json> [quality]\n", argv[0]);
        return 1;
    }
    int quality = (argc >= 5) ? atoi(argv[4]) : 60;

    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror("open wav"); return 1; }
    fseek(f, 0, SEEK_END);
    long fsize = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint8_t *buf = (uint8_t *)malloc((size_t)fsize);
    if (!buf || (long)fread(buf, 1, (size_t)fsize, f) != fsize) {
        fprintf(stderr, "read wav failed\n");
        fclose(f);
        free(buf);
        return 1;
    }
    fclose(f);

    if (fsize < 44 || memcmp(buf, "RIFF", 4) != 0 || memcmp(buf + 8, "WAVE", 4) != 0) {
        fprintf(stderr, "not a RIFF/WAVE file\n");
        free(buf);
        return 1;
    }

    int channels = 0, sample_rate = 0, bits = 0;
    const uint8_t *pcm = NULL;
    uint32_t pcm_bytes = 0;
    long pos = 12;
    while (pos + 8 <= fsize) {
        uint32_t csize = rd32(buf + pos + 4);
        if (memcmp(buf + pos, "fmt ", 4) == 0 && csize >= 16) {
            uint16_t fmt = rd16(buf + pos + 8);
            if (fmt != 1) { fprintf(stderr, "only PCM WAV supported (got %u)\n", fmt); free(buf); return 1; }
            channels = rd16(buf + pos + 10);
            sample_rate = (int)rd32(buf + pos + 12);
            bits = rd16(buf + pos + 22);
        } else if (memcmp(buf + pos, "data", 4) == 0) {
            pcm = buf + pos + 8;
            pcm_bytes = csize;
            if (pos + 8 + (long)pcm_bytes > fsize) pcm_bytes = (uint32_t)(fsize - pos - 8);
        }
        pos += 8 + (long)csize + (csize & 1);
    }

    if (!pcm || bits != 16 || (channels != 1 && channels != 2)) {
        fprintf(stderr, "invalid WAV params: ch=%d rate=%d bits=%d\n", channels, sample_rate, bits);
        free(buf);
        return 1;
    }

    int total_frames = (int)(pcm_bytes / (uint32_t)(channels * 2));
    XmaEncoder *enc = xma_encoder_new(channels, sample_rate, quality);
    if (!enc) { fprintf(stderr, "xma_encoder_new failed\n"); free(buf); return 1; }

    float chunk[4096 * 2];
    int idx = 0;
    while (idx < total_frames) {
        int n = total_frames - idx;
        if (n > 4096) n = 4096;
        for (int i = 0; i < n * channels; ++i) {
            int16_t s = (int16_t)rd16(pcm + (size_t)((idx * channels + i) * 2));
            chunk[i] = (float)s / 32768.0f;
        }
        if (xma_encoder_push(enc, chunk, n) != 0) {
            fprintf(stderr, "xma_encoder_push failed\n");
            xma_encoder_free(enc);
            free(buf);
            return 1;
        }
        idx += n;
    }
    if (xma_encoder_finish(enc) != 0) {
        fprintf(stderr, "xma_encoder_finish failed\n");
        xma_encoder_free(enc);
        free(buf);
        return 1;
    }

    int64_t samples = xma_encoder_samples(enc);
    int64_t frames = xma_encoder_frames(enc);
    int trim_end = xma_encoder_trim_end(enc);

    uint8_t *out = NULL;
    size_t out_len = 0;
    uint32_t *seek = NULL;
    size_t seek_len = 0;
    uint32_t last_frame_bit = 0;
    if (xma1_pack(enc, &out, &out_len, &seek, &seek_len, &last_frame_bit) != 0) {
        fprintf(stderr, "xma1_pack failed\n");
        xma_encoder_free(enc);
        free(buf);
        return 1;
    }

    FILE *fo = fopen(argv[2], "wb");
    if (!fo || fwrite(out, 1, out_len, fo) != out_len) {
        fprintf(stderr, "write out bin failed\n");
        if (fo) fclose(fo);
        return 1;
    }
    fclose(fo);

    FILE *fj = fopen(argv[3], "w");
    if (!fj) { perror("open json"); return 1; }
    int subframes = (512 - trim_end + 127) / 128;
    fprintf(fj, "{\"channels\":%d,\"sample_rate\":%d,\"samples\":%lld,\"frames\":%lld,\"trim_end\":%d,\"last_frame_bit\":%u,\"subframes\":%d,\"data_len\":%zu,\"seek\":[",
            channels, sample_rate, (long long)samples, (long long)frames, trim_end, last_frame_bit, subframes, out_len);
    for (size_t i = 0; i < seek_len; ++i) {
        fprintf(fj, "%s%u", i ? "," : "", seek[i]);
    }
    fprintf(fj, "]}\n");
    fclose(fj);

    xma_free(out);
    xma_free(seek);
    xma_encoder_free(enc);
    free(buf);
    return 0;
}
