#ifndef HEADER_H
#define HEADER_H

#include <stdint.h>
#include "../include/common.h"

/* Parse the incoming buffer and populate pkt. Returns 0 on success. */
int parse_header(const char *buf, size_t buf_len, Packet *pkt);

#endif /* HEADER_H */
