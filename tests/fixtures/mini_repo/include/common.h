#ifndef COMMON_H
#define COMMON_H

#include <stddef.h>
#include <stdint.h>

#define MAX_PAYLOAD_SIZE 1024

typedef struct {
    uint32_t length;
    uint8_t  data[MAX_PAYLOAD_SIZE];
} Packet;

#endif /* COMMON_H */
