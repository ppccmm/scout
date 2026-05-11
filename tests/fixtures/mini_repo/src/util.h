#ifndef UTIL_H
#define UTIL_H

#include <stddef.h>

/* Copy at most dst_size bytes from src into dst. Returns bytes copied. */
int copy_payload(char *dst, size_t dst_size, const char *src, size_t src_len);

/* Safe strlen with a maximum limit. */
size_t safe_strlen(const char *s, size_t max_len);

#endif /* UTIL_H */
