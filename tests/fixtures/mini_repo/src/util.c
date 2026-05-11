#include "util.h"
#include "../include/common.h"
#include <string.h>
#include <stddef.h>

/*
 * Vulnerable: copies src_len bytes from src without checking dst_size.
 * An attacker who controls src_len can overflow dst.
 */
int copy_payload(char *dst, size_t dst_size, const char *src, size_t src_len)
{
    /* BUG: should be memcpy(dst, src, src_len < dst_size ? src_len : dst_size) */
    memcpy(dst, src, src_len);
    return (int)src_len;
}

/*
 * Safe: walks s up to max_len characters.
 */
size_t safe_strlen(const char *s, size_t max_len)
{
    size_t i = 0;
    while (i < max_len && s[i] != '\0') {
        i++;
    }
    return i;
}
