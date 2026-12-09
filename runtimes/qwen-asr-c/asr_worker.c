/*
 * Long-running wrapper around antirez/qwen-asr so the Python backend can use
 * the C runtime without reloading the model for every segment.
 *
 * Protocol (stdin/stdout, binary):
 *   request:  "<language> <n_samples>\n" followed by n_samples int16 LE PCM (16 kHz mono)
 *             language is a name like English, or "auto"
 *   response: "OK <text on one line>\n"  or  "ERR <message>\n"
 * The worker prints "READY\n" once the model is loaded.
 *
 * Usage: asr_worker <model_dir> [threads]
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

#include "qwen_asr.h"
#include "qwen_asr_kernels.h"

static int read_exact(void *buf, size_t n) {
    return fread(buf, 1, n, stdin) == n;
}

static void reply_text(const char *text) {
    fputs("OK ", stdout);
    for (const char *p = text; *p; p++)
        fputc((*p == '\n' || *p == '\r') ? ' ' : *p, stdout);
    fputc('\n', stdout);
    fflush(stdout);
}

static void reply_error(const char *msg) {
    fprintf(stdout, "ERR %s\n", msg);
    fflush(stdout);
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s <model_dir> [threads]\n", argv[0]);
        return 1;
    }
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    qwen_verbose = 0;
    qwen_set_threads(argc > 2 ? atoi(argv[2]) : qwen_get_num_cpus());

    qwen_ctx_t *ctx = qwen_load(argv[1]);
    if (!ctx) {
        fprintf(stderr, "failed to load model from %s\n", argv[1]);
        return 1;
    }
    qwen_set_token_callback(ctx, NULL, NULL);
    puts("READY");
    fflush(stdout);

    char header[128];
    while (fgets(header, sizeof header, stdin)) {
        char language[64];
        long n = 0;
        if (sscanf(header, "%63s %ld", language, &n) != 2 || n < 0 || n > 16000L * 600) {
            reply_error("bad header");
            break;  /* stream is out of sync, give up */
        }

        int16_t *pcm = malloc((size_t)n * sizeof *pcm);
        float *samples = malloc((size_t)n * sizeof *samples);
        if (!pcm || !samples || !read_exact(pcm, (size_t)n * sizeof *pcm)) {
            free(pcm);
            free(samples);
            reply_error("could not read audio");
            break;
        }
        for (long i = 0; i < n; i++) samples[i] = pcm[i] / 32768.0f;
        free(pcm);

        const char *lang = strcmp(language, "auto") == 0 ? NULL : language;
        if (qwen_set_force_language(ctx, lang) != 0) {
            free(samples);
            reply_error("unsupported language");
            continue;
        }

        char *text = qwen_transcribe_audio(ctx, samples, (int)n);
        free(samples);
        if (text) {
            reply_text(text);
            free(text);
        } else {
            reply_error("transcription failed");
        }
    }

    qwen_free(ctx);
    return 0;
}
