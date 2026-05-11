#include "header.h"
#include "util.h"
#include <string.h>
#include <stdint.h>

static uint32_t read_u32(const char *buf)
{
    uint32_t val = 0;
    memcpy(&val, buf, sizeof(uint32_t));
    return val;
}

int parse_header(const char *buf, size_t buf_len, Packet *pkt)
{
    if (buf_len < sizeof(uint32_t)) {
        return -1;
    }

    pkt->length = read_u32(buf);
    const char *payload = buf + sizeof(uint32_t);
    size_t payload_len = buf_len - sizeof(uint32_t);

    /* Delegates to copy_payload which contains the actual vulnerability */
    return copy_payload((char *)pkt->data, sizeof(pkt->data), payload, pkt->length);
}
