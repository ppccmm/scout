#include "header.h"
#include "../include/common.h"
#include <stdio.h>
#include <string.h>

int main(int argc, char *argv[])
{
    if (argc < 2) {
        fprintf(stderr, "Usage: %s <input>\n", argv[0]);
        return 1;
    }

    const char *input = argv[1];
    size_t input_len = strlen(input);

    Packet pkt;
    memset(&pkt, 0, sizeof(pkt));

    int rc = parse_header(input, input_len, &pkt);
    if (rc < 0) {
        fprintf(stderr, "parse_header failed: %d\n", rc);
        return 2;
    }

    printf("Parsed %u bytes of payload\n", pkt.length);
    return 0;
}
